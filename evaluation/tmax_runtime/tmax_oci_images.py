#!/usr/bin/env python3
"""Manage TMax images for the daemonless skopeo/umoci/crun sandbox."""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path


DEFAULT_ROOT = Path(os.environ.get("ORIGENT_OCI_ROOT", "/tmp/origent-oci"))
DEFAULT_LOCAL_ROOT = Path(os.environ.get("ORIGENT_OCI_LOCAL_ROOT", "/tmp/origent-oci-local"))
DEFAULT_PARQUET = Path(os.environ.get("ORIGENT_IMAGE_MANIFEST", "images.parquet"))
DEFAULT_PROXY = os.environ.get("ORIGENT_OCI_PROXY", "")
EMPTY_CAPABILITIES = {
    "bounding": [],
    "effective": [],
    "inheritable": [],
    "permitted": [],
    "ambient": [],
}


def image_key(image: str) -> str:
    return hashlib.sha256(image.encode()).hexdigest()[:24]


def proxy_env(proxy: str) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "HTTP_PROXY": proxy,
            "HTTPS_PROXY": proxy,
            "http_proxy": proxy,
            "https_proxy": proxy,
        }
    )
    return env


def locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+")
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


class ImageStore:
    def __init__(self, root: Path, local_root: Path, proxy: str):
        self.root = root
        self.local_root = local_root
        self.proxy = proxy
        direct = (root / "index.json").is_file() and not (root / "cache" / "oci" / "index.json").is_file()
        self.layout = root if direct else root / "cache" / "oci"
        self.manifest_dir = root / "manifests" / "images"
        self.inventory_path = root / "manifests" / "tmax-images.jsonl"
        self.shared_lock_dir = root / "locks"
        self.local_lock_dir = local_root / "locks"
        self.template_dir = local_root / "templates"
        self.episode_dir = local_root / "episodes"
        self.crun_root = local_root / "crun"

    def initialize(self) -> None:
        for path in (
            self.layout.parent,
            self.manifest_dir,
            self.shared_lock_dir,
            self.local_lock_dir,
            self.template_dir,
            self.episode_dir,
            self.crun_root,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def write_inventory(self, parquet: Path) -> list[dict]:
        import pyarrow.parquet as pq

        rows = pq.read_table(parquet, columns=["env_config"]).to_pylist()
        counts = collections.Counter(row["env_config"]["image"] for row in rows)
        items = [
            {"rank": rank, "image": image, "key": image_key(image), "count": count}
            for rank, (image, count) in enumerate(
                sorted(counts.items(), key=lambda item: (-item[1], item[0])), start=1
            )
        ]
        tmp = self.inventory_path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            for item in items:
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")
        os.replace(tmp, self.inventory_path)
        return items

    def read_inventory(self) -> list[dict]:
        with self.inventory_path.open(encoding="utf-8") as handle:
            return [json.loads(line) for line in handle]

    def cached_keys(self) -> set[str]:
        index_path = self.layout / "index.json"
        if not index_path.exists():
            return set()
        index = json.loads(index_path.read_text(encoding="utf-8"))
        return {
            descriptor.get("annotations", {}).get("org.opencontainers.image.ref.name")
            for descriptor in index.get("manifests", [])
        }

    def _resolve_oci_ref(self, image: str, cached: set[str]) -> str | None:
        if image in cached:
            return image
        key = image_key(image)
        if key in cached:
            return key
        return None

    def cache(self, image: str) -> Path:
        self.initialize()
        if self._resolve_oci_ref(image, self.cached_keys()) is not None:
            return self.layout
        key = image_key(image)
        with locked(self.shared_lock_dir / "oci-layout.lock"):
            if self._resolve_oci_ref(image, self.cached_keys()) is None:
                subprocess.run(
                    [
                        "skopeo",
                        "copy",
                        "--retry-times",
                        "3",
                        f"docker://{image}",
                        f"oci:{self.layout}:{key}",
                    ],
                    check=True,
                    env=proxy_env(self.proxy),
                )
            metadata = {
                "image": image,
                "key": key,
                "cached_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            }
            (self.manifest_dir / f"{key}.json").write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        return self.layout

    @staticmethod
    def patch_runtime_config(path: Path) -> None:
        config = json.loads(path.read_text(encoding="utf-8"))
        linux = config["linux"]
        linux["namespaces"] = [item for item in linux["namespaces"] if item["type"] != "user"]
        for field in ("uidMappings", "gidMappings", "resources", "cgroupsPath"):
            linux.pop(field, None)

        process = config["process"]
        process.pop("oomScoreAdj", None)
        process["capabilities"] = EMPTY_CAPABILITIES
        process["noNewPrivileges"] = True
        process["terminal"] = False
        config["root"]["readonly"] = False
        path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")

    def _unpack(self, image: str, key: str, oci_ref: str | None = None) -> Path:
        template = self.template_dir / key
        ref = oci_ref or key
        with locked(self.local_lock_dir / f"unpack-{key}.lock"):
            if (template / ".ready").exists():
                return template
            tmp = template.with_name(f"{key}.tmp-{os.getpid()}")
            shutil.rmtree(tmp, ignore_errors=True)
            subprocess.run(
                [
                    "umoci",
                    "unpack",
                    "--rootless",
                    "--image",
                    f"{self.layout}:{ref}",
                    str(tmp),
                ],
                check=True,
            )
            self.patch_runtime_config(tmp / "config.json")
            (tmp / ".source.json").write_text(
                json.dumps({"image": image, "key": key, "oci_ref": ref}, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            (tmp / ".ready").touch()
            shutil.rmtree(template, ignore_errors=True)
            os.replace(tmp, template)
        return template

    def unpack(self, image: str) -> Path:
        self.initialize()
        key = image_key(image)
        template = self.template_dir / key
        if (template / ".ready").exists():
            return template
        self.cache(image)
        ref = self._resolve_oci_ref(image, self.cached_keys()) or key
        return self._unpack(image, key, oci_ref=ref)

    def unpack_cached(self, image: str, cached_keys: set[str]) -> Path:
        ref = self._resolve_oci_ref(image, cached_keys)
        if ref is None:
            raise RuntimeError(f"Image is not present in the OCI cache: {image}")
        return self._unpack(image, image_key(image), oci_ref=ref)

    def status(self) -> dict:
        self.initialize()
        templates = list(self.template_dir.glob("*/.ready"))
        cached = self.cached_keys()
        return {
            "root": str(self.root),
            "local_root": str(self.local_root),
            "inventory": str(self.inventory_path),
            "inventory_count": len(self.read_inventory()) if self.inventory_path.exists() else 0,
            "cached_images": len(cached),
            "unpacked_templates": len(templates),
        }


def prepare_cached_many(
    store: ImageStore,
    images: list[str],
    workers: int,
):
    if workers < 1:
        raise ValueError("workers must be positive")

    store.initialize()
    cached_keys = store.cached_keys()
    missing = [image for image in images if store._resolve_oci_ref(image, cached_keys) is None]
    if missing:
        preview = ", ".join(missing[:5])
        raise RuntimeError(f"{len(missing)} images are missing from the OCI cache: {preview}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(store.unpack_cached, image, cached_keys): image
            for image in images
        }
        for future in concurrent.futures.as_completed(futures):
            image = futures[future]
            template = future.result()
            yield {
                "image": image,
                "key": image_key(image),
                "template": str(template),
            }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--local-root", type=Path, default=DEFAULT_LOCAL_ROOT)
    parser.add_argument("--proxy", default=DEFAULT_PROXY)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init")
    init.add_argument("--parquet", type=Path, default=DEFAULT_PARQUET)

    cache = subparsers.add_parser("cache")
    cache.add_argument("images", nargs="+")

    prepare = subparsers.add_parser("prepare")
    prepare.add_argument("images", nargs="+")

    prepare_cached = subparsers.add_parser("prepare-cached")
    prepare_cached.add_argument("--image-list", type=Path, required=True)
    prepare_cached.add_argument("--workers", type=int, default=24)

    prefetch = subparsers.add_parser("prefetch")
    prefetch.add_argument("--count", type=int, required=True)
    prefetch.add_argument("--unpack", action="store_true")

    subparsers.add_parser("status")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    store = ImageStore(args.root, args.local_root, args.proxy)
    store.initialize()

    if args.command == "init":
        items = store.write_inventory(args.parquet)
        print(json.dumps({"rows": sum(item["count"] for item in items), "unique_images": len(items)}))
    elif args.command == "cache":
        for image in args.images:
            store.cache(image)
            print(json.dumps({"image": image, "key": image_key(image), "state": "cached"}))
    elif args.command == "prepare":
        for image in args.images:
            template = store.unpack(image)
            print(json.dumps({"image": image, "key": image_key(image), "template": str(template)}))
    elif args.command == "prepare-cached":
        images = [line.strip() for line in args.image_list.read_text().splitlines() if line.strip()]
        for item in prepare_cached_many(store, images, args.workers):
            print(json.dumps(item, ensure_ascii=False), flush=True)
    elif args.command == "prefetch":
        for item in store.read_inventory()[: args.count]:
            if args.unpack:
                template = store.unpack(item["image"])
                item["template"] = str(template)
            else:
                store.cache(item["image"])
            print(json.dumps(item, ensure_ascii=False))
    else:
        print(json.dumps(store.status(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
