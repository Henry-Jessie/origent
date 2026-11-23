#!/usr/bin/env python3
"""Repository-scoped paths for HWE artifacts."""

from __future__ import annotations

import re
from pathlib import Path


def slug(value: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value).strip())
    text = text.strip("-._")
    if not text:
        raise ValueError(f"empty path component: {value!r}")
    return text.lower()


def repo_slug(repository: str) -> str:
    owner, name = repository.strip().lower().split("/", 1)
    if not owner or not name or "/" in name:
        raise ValueError(f"repository must be owner/name: {repository!r}")
    return f"{slug(owner)}__{slug(name)}"


def repository_dir(profile_runs: Path, repository: str) -> Path:
    return profile_runs / "repositories" / repo_slug(repository)


def case_run_dir(profile_runs: Path, repository: str) -> Path:
    return repository_dir(profile_runs, repository) / "generation"


def psgen_dir(profile_runs: Path, repository: str) -> Path:
    return repository_dir(profile_runs, repository) / "psgen"


def final_dir(profile_runs: Path, repository: str) -> Path:
    return profile_runs / "final" / repo_slug(repository)


def final_repo_dir(final_root: Path, repository: str) -> Path:
    """Return a repository directory below an already-selected final root."""

    return final_root / repo_slug(repository)


def gpt_reference_dir(profile_runs: Path, repository: str) -> Path:
    return profile_runs / "gpt_reference" / repo_slug(repository)
