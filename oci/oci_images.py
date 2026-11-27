#!/usr/bin/env python3
"""Inspect, verify, and restore OriGent OCI image archives into Docker.

Supports standard OCI Image Layout directories containing both gzip and
zstd-compressed layer blobs (with deduplicated shared layers across tasks).

Examples:
  # List all images in an OCI layout
  python3 oci/oci_images.py list /path/to/OriGent-RL-Data/images

  # Filter images by regex on tag name
  python3 oci/oci_images.py list /path/to/OriGent-RL-Data/images --filter '^origent-rl:9e7e'

  # Verify blob SHA-256 digests and manifest integrity
  python3 oci/oci_images.py verify /path/to/OriGent-RL-Data/images --check-digests --workers 8

  # Restore specific image tags into local Docker (streams zstd -> docker load)
  python3 oci/oci_images.py restore /path/to/OriGent-RL-Data/images \
    --ref origent-rl:<24-hex>

  # Restore a list of refs looked up from instance_to_image.tsv in batches
  python3 oci/oci_images.py restore /path/to/OriGent-RL-Data/images \
    --refs-file verilator-refs.txt --batch-size 16
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

MT_ZSTD = "application/vnd.oci.image.layer.v1.tar+zstd"
MT_GZIP = "application/vnd.oci.image.layer.v1.tar+gzip"
REF_ANNOTATION = "org.opencontainers.image.ref.name"
ANN_RAW_SIZE = "origent.layer.uncompressed_size"


def blob_path(layout: Path, digest: str) -> Path:
    algo, hex_digest = digest.split(":", 1)
    return layout / "blobs" / algo / hex_digest


def load_index(layout: Path) -> dict:
    index_path = layout / "index.json"
    if not index_path.is_file():
        raise FileNotFoundError(f"OCI index.json not found under {layout}")
    return json.loads(index_path.read_text(encoding="utf-8"))


def load_raw_sizes_tsv(layout: Path) -> dict[str, int]:
    """Optional fallback map from blob digest -> uncompressed tar size via layers.tsv."""
    tsv = layout / "layers.tsv"
    if not tsv.is_file():
        return {}
    raw_by_blob: dict[str, int] = {}
    for line in tsv.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) >= 5 and parts[4] != "-":
            raw_by_blob[parts[1]] = int(parts[4])
    return raw_by_blob


def index_descriptors_by_ref(layout: Path) -> dict[str, dict]:
    index = load_index(layout)
    mapping: dict[str, dict] = {}
    for item in index.get("manifests", []):
        ref = (item.get("annotations") or {}).get(REF_ANNOTATION, "")
        if ref:
            mapping[ref] = item
    return mapping


def index_by_ref(layout: Path) -> dict[str, str]:
    return {ref: item["digest"] for ref, item in index_descriptors_by_ref(layout).items()}


def cmd_list(args: argparse.Namespace) -> int:
    by_ref = index_by_ref(args.layout)
    pattern = re.compile(args.filter) if args.filter else None
    matched = [ref for ref in sorted(by_ref) if pattern is None or pattern.search(ref)]
    for ref in matched:
        if args.with_digest:
            print(f"{ref}\t{by_ref[ref]}")
        else:
            print(ref)
    print(f"# total={len(matched)}", file=sys.stderr)
    return 0


def _verify_blob(layout: Path, digest: str, expected_size: int) -> None:
    path = blob_path(layout, digest)
    if not path.is_file():
        raise FileNotFoundError(f"missing blob {digest} at {path}")
    actual_size = path.stat().st_size
    if actual_size != expected_size:
        raise ValueError(f"size mismatch for {digest}: {actual_size} != {expected_size}")
    algo, hex_digest = digest.split(":", 1)
    if algo != "sha256":
        raise ValueError(f"unsupported digest algorithm: {digest}")
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(4 * 1024 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
    if hasher.hexdigest() != hex_digest:
        raise ValueError(f"sha256 mismatch for {digest}")


def cmd_verify(args: argparse.Namespace) -> int:
    descs_by_ref = index_descriptors_by_ref(args.layout)
    refs = args.ref if args.ref else sorted(descs_by_ref)
    blobs_to_check: dict[str, int] = {}
    for ref in refs:
        if ref not in descs_by_ref:
            raise KeyError(f"ref not found in index.json: {ref}")
        desc = descs_by_ref[ref]
        man_digest = desc["digest"]
        man_size = desc["size"]
        man_path = blob_path(args.layout, man_digest)
        blobs_to_check[man_digest] = man_size
        man = json.loads(man_path.read_text(encoding="utf-8"))
        blobs_to_check[man["config"]["digest"]] = man["config"]["size"]
        for layer in man["layers"]:
            blobs_to_check[layer["digest"]] = layer["size"]

    if args.check_digests:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = [
                pool.submit(_verify_blob, args.layout, digest, size)
                for digest, size in blobs_to_check.items()
            ]
            for fut in futs:
                fut.result()
    else:
        for digest, size in blobs_to_check.items():
            path = blob_path(args.layout, digest)
            if not path.is_file():
                raise FileNotFoundError(f"missing blob {digest} at {path}")
            if path.stat().st_size != size:
                raise ValueError(f"size mismatch for {digest}")

    print(
        json.dumps(
            {
                "status": "ok",
                "refs_checked": len(refs),
                "unique_blobs": len(blobs_to_check),
                "digests_verified": bool(args.check_digests),
            }
        )
    )
    return 0


def _zstd_uncompressed_size(path: Path) -> int:
    """Query exact uncompressed size via `zstd -lv` when metadata annotation is absent."""
    out = subprocess.check_output(["zstd", "-l", "--quiet", str(path)], text=True)
    # Fallback: stream-count bytes if zstd frame has no content size in header
    proc = subprocess.Popen(["zstd", "-dc", str(path)], stdout=subprocess.PIPE)
    assert proc.stdout is not None
    total = 0
    while True:
        chunk = proc.stdout.read(4 * 1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
    if proc.wait() != 0:
        raise RuntimeError(f"zstd -dc failed on {path}")
    return total


def _restore_batch(
    layout: Path,
    by_ref: dict[str, str],
    raw_by_blob: dict[str, int],
    refs: list[str],
    docker_bin: str,
) -> None:
    entries = []
    configs: dict[str, int] = {}
    layers: dict[tuple[str, str], int | None] = {}
    need_zstd = False

    for ref in refs:
        if ref not in by_ref:
            raise KeyError(f"ref not found in index.json: {ref}")
        man = json.loads(blob_path(layout, by_ref[ref]).read_text(encoding="utf-8"))
        cfg_d = man["config"]["digest"]
        configs[cfg_d] = man["config"]["size"]
        lay_paths = []
        for layer in man["layers"]:
            ld = layer["digest"]
            mt = layer.get("mediaType", MT_GZIP)
            if mt == MT_ZSTD:
                need_zstd = True
                ann_sz = (layer.get("annotations") or {}).get(ANN_RAW_SIZE)
                if ann_sz is not None:
                    raw_sz = int(ann_sz)
                elif ld in raw_by_blob:
                    raw_sz = raw_by_blob[ld]
                else:
                    raw_sz = _zstd_uncompressed_size(blob_path(layout, ld))
                layers[(ld, mt)] = raw_sz
                lay_paths.append("blobs/sha256/" + ld.split(":", 1)[1] + ".tar")
            else:
                layers[(ld, mt)] = None
                lay_paths.append("blobs/sha256/" + ld.split(":", 1)[1])
        entries.append(
            {
                "Config": "blobs/sha256/" + cfg_d.split(":", 1)[1],
                "RepoTags": [ref],
                "Layers": lay_paths,
            }
        )

    if need_zstd and shutil.which("zstd") is None:
        raise RuntimeError("zstd binary is required to restore zstd-compressed OCI layers")

    proc = subprocess.Popen([docker_bin, "load"], stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        with tarfile.open(fileobj=proc.stdin, mode="w|") as tf:
            manifest_bytes = json.dumps(entries).encode("utf-8")
            ti = tarfile.TarInfo("manifest.json")
            ti.size = len(manifest_bytes)
            tf.addfile(ti, io.BytesIO(manifest_bytes))

            for cfg_d in sorted(configs):
                tf.add(
                    blob_path(layout, cfg_d),
                    arcname="blobs/sha256/" + cfg_d.split(":", 1)[1],
                )

            for (ld, mt), raw_sz in sorted(layers.items()):
                bp = blob_path(layout, ld)
                if mt == MT_ZSTD:
                    assert raw_sz is not None
                    ti = tarfile.TarInfo("blobs/sha256/" + ld.split(":", 1)[1] + ".tar")
                    ti.size = raw_sz
                    dec = subprocess.Popen(["zstd", "-dc", str(bp)], stdout=subprocess.PIPE)
                    assert dec.stdout is not None
                    tf.addfile(ti, dec.stdout)
                    trailing = dec.stdout.read()
                    if trailing:
                        raise RuntimeError(f"trailing bytes from zstd -dc for {ld}")
                    if dec.wait() != 0:
                        raise RuntimeError(f"zstd -dc failed for {ld}")
                else:
                    tf.add(bp, arcname="blobs/sha256/" + ld.split(":", 1)[1])
    finally:
        proc.stdin.close()

    if proc.wait() != 0:
        raise RuntimeError(f"{docker_bin} load exited with code {proc.returncode}")


def cmd_restore(args: argparse.Namespace) -> int:
    by_ref = index_by_ref(args.layout)
    refs: list[str] = list(args.ref or [])
    if args.refs_file:
        for line in args.refs_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                refs.append(line)
    if args.all:
        refs = sorted(by_ref)
    if not refs:
        raise SystemExit("Specify at least one --ref, --refs-file, or --all")

    refs = list(dict.fromkeys(refs))
    raw_by_blob = load_raw_sizes_tsv(args.layout)
    batch_size = max(1, args.batch_size)
    for start in range(0, len(refs), batch_size):
        batch = refs[start : start + batch_size]
        print(
            f"[restore] loading {start + 1}..{start + len(batch)} of {len(refs)} images...",
            file=sys.stderr,
            flush=True,
        )
        _restore_batch(args.layout, by_ref, raw_by_blob, batch, args.docker_bin)
    print(f"[restore] done ({len(refs)} images loaded)", file=sys.stderr)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inspect, verify, and restore OriGent OCI image archives."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List image references in an OCI layout.")
    p_list.add_argument("layout", type=Path)
    p_list.add_argument("--filter", help="Optional regex filter on image reference.")
    p_list.add_argument("--with-digest", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_verify = sub.add_parser("verify", help="Verify OCI manifest and blob integrity.")
    p_verify.add_argument("layout", type=Path)
    p_verify.add_argument("--ref", action="append", default=[])
    p_verify.add_argument("--check-digests", action="store_true", help="Re-hash every blob with SHA256.")
    p_verify.add_argument("--workers", type=int, default=8)
    p_verify.set_defaults(func=cmd_verify)

    p_restore = sub.add_parser("restore", help="Stream OCI images into local Docker via docker load.")
    p_restore.add_argument("layout", type=Path)
    p_restore.add_argument("--ref", action="append", default=[], help="Image ref to restore (repeatable).")
    p_restore.add_argument("--refs-file", type=Path, help="File with one image ref per line.")
    p_restore.add_argument("--all", action="store_true", help="Restore every image in index.json.")
    p_restore.add_argument("--batch-size", type=int, default=16, help="Images per docker load stream.")
    p_restore.add_argument("--docker-bin", default="docker")
    p_restore.set_defaults(func=cmd_restore)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
