#!/usr/bin/env python3
"""Small shared helpers for repository-level HWE PSGen intake."""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path
from typing import Any


def is_prepared_head(value: Any) -> bool:
    text = str(value or "").strip()
    if len(text) != 40:
        return False
    return all(char in "0123456789abcdefABCDEF" for char in text)


def load_seed_heads(root: Path | None) -> dict[str, str]:
    if root is None:
        return {}
    heads: dict[str, str] = {}
    for path in sorted(root.glob("*/tests/baseline_head.txt")):
        case_id = path.parent.parent.name
        head = path.read_text(encoding="utf-8").strip()
        if not is_prepared_head(head):
            raise ValueError(f"invalid seed prepared head: {path}")
        previous = heads.get(case_id)
        if previous is not None and previous != head.lower():
            raise ValueError(f"conflicting seed prepared heads for {case_id}")
        heads[case_id] = head.lower()
    return heads


def read_image_head(
    image: str,
    workdir: str,
    *,
    docker_bin: str = "docker",
    timeout_sec: int = 600,
) -> str:
    process = subprocess.run(
        [
            docker_bin,
            "run",
            "--rm",
            "--network",
            "none",
            "--entrypoint",
            "bash",
            image,
            "-lc",
            f"git -C {shlex.quote(workdir)} rev-parse --verify 'HEAD^{{commit}}'",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
    )
    head = process.stdout.strip()
    if not is_prepared_head(head):
        raise ValueError(f"invalid prepared head from image {image}: {head!r}")
    return head.lower()
