#!/usr/bin/env python3
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from harness.repos.common import PreparedTaskSpec


def load_template(spec: str):
    module_name, attr = spec.split(":", 1)
    module = importlib.import_module(module_name)
    return getattr(module, attr)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render a repository ImageBase or ImageDefault Docker build context."
    )
    parser.add_argument(
        "--template",
        required=True,
        help="Import path, for example harness.repos.cpp.circt:template.",
    )
    parser.add_argument("--profile", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument(
        "--base-commit",
        help="When set, render a prepared task build context for this base commit.",
    )
    parser.add_argument(
        "--prepare-script",
        type=Path,
        help="Optional environment setup script to run after checkout instead of the profile default.",
    )
    parser.add_argument(
        "--image-name",
        help="Target image name to build. For prepared cases, use a case-owned name.",
    )
    parser.add_argument("--metadata-json", type=Path)
    args = parser.parse_args()

    if args.prepare_script and not args.base_commit:
        parser.error("--prepare-script requires --base-commit")

    template = load_template(args.template)
    profile = template.get_profile(args.profile)
    task = None
    prepare_script = ""
    if args.base_commit:
        if args.prepare_script:
            prepare_script = args.prepare_script.read_text(encoding="utf-8")
        task = PreparedTaskSpec(
            base_commit=args.base_commit,
            prepare_script=prepare_script,
        )

    if task is None:
        image = template.image_base(args.profile)
        image_kind = "image_base"
    else:
        image = template.image_default(args.profile, task)
        image_kind = "image_default"

    image.write_context(args.output_dir)
    target_image_name = args.image_name or profile.image_name

    metadata = {
        "repo": template.repo,
        "language": template.language,
        "profile": profile.name,
        "image_kind": image_kind,
        "image_name": target_image_name,
        "base_image": profile.base_image,
        "workdir": profile.workdir,
        "context_dir": str(args.output_dir),
    }
    if task:
        metadata["base_commit"] = task.base_commit
        metadata["has_prepare_script"] = bool(task.prepare_script.strip())
    text = json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True)
    if args.metadata_json:
        args.metadata_json.parent.mkdir(parents=True, exist_ok=True)
        args.metadata_json.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
