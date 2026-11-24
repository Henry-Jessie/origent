#!/usr/bin/env python3
"""Download and materialize OriGent Harbor tasks from Hugging Face Datasets.

Example:
  python3 oci/download_tasks.py \
    --repo-id <HF_ORG>/OriGent-RL-Data \
    --output-dir ./OriGent-RL-Data \
    --allow-pattern "tasks/verilator__verilator-*" \
    --allow-pattern instance_to_image.tsv \
    --image-map ./OriGent-RL-Data/instance_to_image.tsv
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download OriGent Harbor task definitions from Hugging Face Datasets."
    )
    parser.add_argument(
        "--repo-id",
        required=True,
        help="Hugging Face dataset repository ID (e.g., <HF_ORG>/OriGent-RL-Data).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Local destination directory for materialized Harbor tasks.",
    )
    parser.add_argument(
        "--revision",
        default="main",
        help="Git revision / branch / tag on Hugging Face Hub.",
    )
    parser.add_argument(
        "--allow-pattern",
        action="append",
        default=None,
        help="Optional glob pattern(s) passed to snapshot_download (e.g., 'tasks/verilator__verilator-*').",
    )
    parser.add_argument(
        "--image-map",
        type=Path,
        default=None,
        help="Optional JSON/TSV mapping instance_id -> docker_image to inject into each task.toml.",
    )
    return parser.parse_args()


def load_image_map(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8").strip()
    if path.suffix == ".json":
        import json

        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError(f"Expected JSON object in {path}")
        return {str(k): str(v) for k, v in data.items()}
    mapping: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t") if "\t" in line else line.split()
        if len(parts) < 2:
            raise ValueError(f"Invalid mapping line in {path}: {line!r}")
        mapping[parts[0]] = parts[1]
    return mapping


def inject_docker_images(root: Path, image_map: dict[str, str]) -> int:
    updated = 0
    for toml_path in sorted(root.rglob("task.toml")):
        instance_id = toml_path.parent.name
        image = image_map.get(instance_id)
        if not image:
            continue
        content = toml_path.read_text(encoding="utf-8")
        if re.search(r"(?m)^docker_image\s*=", content):
            new_content = re.sub(
                r"(?m)^docker_image\s*=.*$",
                f'docker_image = "{image}"',
                content,
            )
        else:
            new_content, count = re.subn(
                r"(?m)^(\[environment\]\s*\n)",
                rf'\1docker_image = "{image}"\n',
                content,
                count=1,
            )
            if count != 1:
                raise ValueError(f"No [environment] section in {toml_path}")
        if new_content != content:
            toml_path.write_text(new_content, encoding="utf-8")
            updated += 1
    return updated


def main() -> int:
    args = parse_args()
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise SystemExit(
            "huggingface_hub is required. Install with: pip install huggingface_hub"
        ) from exc

    args.output_dir.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        repo_id=args.repo_id,
        repo_type="dataset",
        revision=args.revision,
        local_dir=str(args.output_dir),
        allow_patterns=args.allow_pattern,
    )
    if args.image_map:
        mapping = load_image_map(args.image_map)
        count = inject_docker_images(args.output_dir, mapping)
        print(f"Injected docker_image into {count} task.toml files.")
    print(f"Tasks ready under {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
