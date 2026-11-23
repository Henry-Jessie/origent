#!/usr/bin/env python3
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter, deque
from pathlib import Path
from typing import Any

from hwe_run_paths import case_run_dir


DEFAULT_PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPLORATION_WORKTREE_ROOT = Path("/tmp/hwe-case-worktrees")
TERMINAL_STATUSES = {
    "success",
    "task_quality_issue",
    "uncreatable",
    "repo_template_needs_update",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run HWE case-configuration Codex workers with local Docker validation.",
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Output override. With one --repo, defaults to its generation directory.",
    )
    parser.add_argument(
        "--run-scope",
        help="Case selection scope recorded in run metadata.",
    )
    parser.add_argument(
        "--run-model",
        default="model",
        help="Model label recorded in run metadata and used for the image prefix.",
    )
    parser.add_argument("--project-root", type=Path, default=DEFAULT_PROJECT_ROOT)
    parser.add_argument("--codex-home", type=Path, required=True)
    parser.add_argument("--codex-bin", default="codex")
    parser.add_argument(
        "--common-prompt",
        type=Path,
        default=Path("prompts/case_config/common_case_config_prompt.md"),
    )
    parser.add_argument("--case-artifact-root", type=Path)
    parser.add_argument(
        "--build-context-root",
        type=Path,
    )
    parser.add_argument("--repo", action="append")
    parser.add_argument(
        "--gpt-reference-source",
        action="append",
        type=Path,
        help="Repository-specific GPT artifact directory; repeat for each source run.",
    )
    parser.add_argument(
        "--gpt-reference-target",
        type=Path,
        help="Canonical profile_runs/gpt_reference/<owner>__<repo> directory.",
    )
    parser.add_argument("--only-number", action="append", type=int)
    parser.add_argument("--only-case-id", action="append")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument(
        "--worker-limit-file",
        type=Path,
        help="File containing the current worker target, between 1 and --workers.",
    )
    parser.add_argument("--max-workers-per-repo", type=int, default=10)
    parser.add_argument("--timeout-sec", type=int, default=14400)
    parser.add_argument("--case-build-timeout", type=int, default=7200)
    parser.add_argument("--image-prefix")
    parser.add_argument("--max-text-chars", type=int, default=8000)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--progress-every", type=int, default=1)
    return parser.parse_args()


def sanitize(value: Any) -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value or "").strip())
    return text.strip("-._") or "unknown"


def repo_slug(repo: str) -> str:
    return sanitize(repo.replace("/", "__")).lower()


def normalized_repo_clone(project_root: Path, repo: str) -> Path:
    return project_root / "repo" / repo.replace("/", "__")


def row_repo(row: dict[str, Any]) -> str:
    repo = row.get("repo") or row.get("full_name")
    if not isinstance(repo, str) or "/" not in repo:
        raise ValueError("missing owner/repository")
    return repo


def row_number(row: dict[str, Any]) -> int:
    value = row.get("number") or row.get("pr_number")
    if value is None:
        raise ValueError("missing PR number")
    return int(value)


def base_commit(row: dict[str, Any]) -> str:
    value = row.get("base_sha") or row.get("base_commit")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", value):
        raise ValueError("missing 40-hex base commit")
    return value.lower()


def case_id_for(row: dict[str, Any]) -> str:
    explicit = row.get("case_id")
    if explicit:
        return sanitize(explicit).lower()
    return f"{repo_slug(row_repo(row))}-pr-{row_number(row)}"


def case_owned_image_name(repo: str, number: int, image_prefix: str) -> str:
    stem = f"hwe-{image_prefix}-{repo_slug(repo).replace('__', '-')}-p{number}"
    return f"{stem}:v1"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def write_jsonl(handle: Any, row: dict[str, Any]) -> None:
    handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    handle.flush()


def python_name(value: str) -> str:
    name = re.sub(r"[^a-z0-9_]+", "_", value.lower()).strip("_")
    if not name:
        raise ValueError(f"cannot derive Python name from {value!r}")
    if name[0].isdigit():
        name = "repo_" + name
    return name


def resolve_repo_assets(project_root: Path, repo: str) -> tuple[str, Path]:
    slug = python_name(repo.rsplit("/", 1)[-1])
    templates = sorted(
        path
        for path in (project_root / "harness/repos").glob(f"*/{slug}.py")
        if path.is_file()
    )
    if len(templates) != 1:
        raise ValueError(
            f"expected one repository template for {repo}, found {len(templates)}"
        )
    template_path = templates[0]
    template_spec = (
        f"harness.repos.{template_path.parent.name}.{slug}:template"
    )
    prompt_path = project_root / "prompts/case_config" / f"{slug}_case_config_prompt.md"
    if not prompt_path.is_file():
        raise FileNotFoundError(prompt_path)
    return template_spec, prompt_path


def resolve_project_path(project_root: Path, path: Path) -> Path:
    return path if path.is_absolute() else project_root / path


def prepare_gpt_references(args: argparse.Namespace) -> None:
    sources = args.gpt_reference_source or []
    if not sources and args.gpt_reference_target is None:
        return

    if not sources or args.gpt_reference_target is None:
        raise ValueError(
            "Reference linking requires both --gpt-reference-source and "
            "--gpt-reference-target"
        )
    if len(args.repo or []) != 1:
        raise ValueError("GLM GPT references require exactly one --repo")

    expected_target = (
        args.project_root
        / "profile_runs/gpt_reference"
        / repo_slug(args.repo[0])
    ).resolve()
    target = resolve_project_path(
        args.project_root,
        args.gpt_reference_target,
    ).resolve()
    if target != expected_target:
        raise ValueError(
            f"GPT reference target must be {expected_target}, got {target}"
        )

    profile_runs = (args.project_root / "profile_runs").resolve()
    references: dict[str, Path] = {}
    for source_arg in sources:
        source = resolve_project_path(args.project_root, source_arg).resolve(strict=True)
        if not source.is_dir():
            raise ValueError(f"GPT reference source is not a directory: {source}")
        try:
            relative = source.relative_to(profile_runs)
        except ValueError as exc:
            raise ValueError(
                f"GPT reference source must be under {profile_runs}: {source}"
            ) from exc
        run_name = relative.as_posix().replace("/", "__")
        lowered = run_name.lower()
        if relative.parts[0] == "gpt_reference" or any(
            token in lowered for token in ("glm", "opus", "deepseek", "psgen", "dryrun")
        ):
            raise ValueError(f"invalid GPT reference source run: {run_name}")
        if run_name in references and references[run_name] != source:
            raise ValueError(f"multiple GPT reference sources from {run_name}")
        references[run_name] = source

    target.mkdir(parents=True, exist_ok=True)
    for run_name, source in sorted(references.items()):
        if any(
            path.is_symlink() and path.resolve() == source
            for path in target.iterdir()
        ):
            continue
        link = target / run_name
        if link.is_symlink():
            if link.resolve(strict=True) != source:
                raise ValueError(f"GPT reference link points elsewhere: {link}")
            continue
        if link.exists():
            raise ValueError(f"GPT reference path is not a symlink: {link}")
        link.symlink_to(
            os.path.relpath(source, target),
            target_is_directory=True,
        )

    args.gpt_reference_source = list(references.values())
    args.gpt_reference_target = target


def load_template_profiles(
    project_root: Path,
    template_spec: str,
) -> list[dict[str, str]]:
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    module_name, attr = template_spec.split(":", 1)
    template = getattr(importlib.import_module(module_name), attr)
    profiles = template.profiles()
    return [
        {
            "name": profile.name,
            "image_name": profile.image_name,
            "base_image": profile.base_image,
            "workdir": profile.workdir,
        }
        for _, profile in sorted(profiles.items())
    ]


def compact_text(value: Any, max_chars: int) -> str:
    text = str(value or "")
    if len(text) <= max_chars:
        return text
    half = max_chars // 2
    return text[:half] + "\n\n[TRUNCATED MIDDLE]\n\n" + text[-half:]


def compact_issue(issue: Any, max_chars: int) -> dict[str, Any]:
    if not isinstance(issue, dict):
        return {"value": compact_text(issue, max_chars)}
    return {
        "number": issue.get("number"),
        "title": issue.get("title") or "",
        "body": compact_text(issue.get("body"), max_chars),
        "state": issue.get("state") or "",
        "html_url": issue.get("html_url") or "",
    }


def source_metadata(row: dict[str, Any]) -> dict[str, Any]:
    excluded = {
        "gold_patch",
        "test_patch",
        "patch",
        "s07_coarse_filter",
        "s08_score",
        "s09_quality_filter",
    }
    return {key: value for key, value in row.items() if key not in excluded}


def remove_path(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def registered_worktrees(repo_clone: Path) -> set[Path]:
    proc = subprocess.run(
        ["git", "-C", str(repo_clone), "worktree", "list", "--porcelain"],
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        message = proc.stderr.strip() or proc.stdout.strip()
        print(
            f"[worktree-cleanup] cannot list {repo_clone}: {message}",
            file=sys.stderr,
            flush=True,
        )
        return set()
    return {
        Path(line.removeprefix("worktree ")).resolve()
        for line in proc.stdout.splitlines()
        if line.startswith("worktree ")
    }


def cleanup_exploration_worktree(task: dict[str, Any]) -> None:
    repo_clone = Path(task["normalized_repo_clone"])
    worktree = Path(task["exploration_worktree"])
    registered = registered_worktrees(repo_clone)
    if worktree.resolve() in registered:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(repo_clone),
                "worktree",
                "remove",
                "--force",
                str(worktree),
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            message = proc.stderr.strip() or proc.stdout.strip()
            print(
                f"[worktree-cleanup] remove failed for {worktree}: {message}",
                file=sys.stderr,
                flush=True,
            )
    try:
        if worktree.exists() or worktree.is_symlink():
            remove_path(worktree)
    except OSError as exc:
        print(
            f"[worktree-cleanup] path cleanup failed for {worktree}: {exc}",
            file=sys.stderr,
            flush=True,
        )
    if worktree.resolve() in registered_worktrees(repo_clone):
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(repo_clone),
                "worktree",
                "prune",
                "--expire",
                "now",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0 or worktree.resolve() in registered_worktrees(repo_clone):
            message = proc.stderr.strip() or proc.stdout.strip()
            print(
                f"[worktree-cleanup] metadata cleanup failed for {worktree}: {message}",
                file=sys.stderr,
                flush=True,
            )


def with_exploration_worktree_lifecycle(function):
    def wrapped(task: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
        if args.dry_run:
            return function(task, args)
        worktree = Path(task["exploration_worktree"])
        worktree.parent.mkdir(parents=True, exist_ok=True)
        cleanup_exploration_worktree(task)
        try:
            return function(task, args)
        finally:
            cleanup_exploration_worktree(task)

    return wrapped


def clear_case(artifact_dir: Path, build_context_dir: Path) -> None:
    for name in (
        "result.json",
        "prepare_script.sh",
        "test.sh",
        "regression.sh",
        "logs",
        "attempts",
    ):
        remove_path(artifact_dir / name)
    remove_path(build_context_dir)


def prompt_for_case(
    *,
    project_root: Path,
    common_prompt: str,
    repo_prompt: str,
    row: dict[str, Any],
    repo: str,
    case_id: str,
    base: str,
    template_spec: str,
    profiles: list[dict[str, str]],
    artifact_dir: Path,
    build_context_dir: Path,
    repo_clone: Path,
    exploration_worktree: Path,
    max_text_chars: int,
    case_build_timeout: int,
    image_prefix: str,
) -> str:
    number = row_number(row)
    image_name = case_owned_image_name(repo, number, image_prefix)
    issues = [
        compact_issue(issue, max_text_chars)
        for issue in (row.get("resolved_issues_data") or [])
    ]
    current_case = {
        "repo": repo,
        "language": row.get("seed_language") or row.get("language") or "",
        "case_id": case_id,
        "number": number,
        "source_url": row.get("html_url") or "",
        "title": row.get("title") or "",
        "body": compact_text(row.get("body"), max_text_chars),
        "merged_at": row.get("merged_at") or "",
        "base_sha": base,
        "changed_files": row.get("modified_files") or [],
        "resolved_issues": issues,
        "repo_template_import_path": template_spec,
        "available_profiles": profiles,
        "case_owned_image_name": image_name,
        "paths": {
            "normalized_repo_clone": str(repo_clone),
            "exploration_worktree": str(exploration_worktree),
            "artifact_dir": str(artifact_dir),
            "case_json": str(artifact_dir / "case.json"),
            "gold_patch": str(artifact_dir / "gold.patch"),
            "prepare_script": str(artifact_dir / "prepare_script.sh"),
            "test_script": str(artifact_dir / "test.sh"),
            "regression_script": str(artifact_dir / "regression.sh"),
            "result_json": str(artifact_dir / "result.json"),
            "logs_dir": str(artifact_dir / "logs"),
            "attempts_dir": str(artifact_dir / "attempts"),
            "build_context_dir": str(build_context_dir),
            "local_executor": str(project_root / "scripts/run_hwe_case_local.py"),
            "required_build_timeout_sec": case_build_timeout,
            "run_id": image_prefix,
        },
        "patch_stats": {
            "gold_file_count": row.get("gold_file_count"),
            "gold_lines_added": row.get("gold_lines_added"),
            "gold_lines_removed": row.get("gold_lines_removed"),
        },
    }
    return (
        common_prompt.rstrip()
        + "\n\n"
        + repo_prompt.rstrip()
        + "\n\n# Current Case\n\n```json\n"
        + json.dumps(current_case, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n```\n\n"
        + (
            "Invoke the supplied local executor with "
            f"`--build-timeout {case_build_timeout}`. This timeout is fixed by "
            "the outer run; do not lower it or replace the executor.\n\n"
        )
        + f"Write the final JSON to `{artifact_dir / 'result.json'}` and return only that JSON.\n"
    )


def materialize_case(
    row: dict[str, Any],
    args: argparse.Namespace,
    common_prompt: str,
) -> dict[str, Any]:
    repo = row_repo(row)
    number = row_number(row)
    base = base_commit(row)
    case_id = case_id_for(row)
    template_spec, prompt_path = resolve_repo_assets(args.project_root, repo)

    generation_dir = case_run_dir(args.project_root / "profile_runs", repo)
    artifact_dir = (
        args.case_artifact_root / repo_slug(repo) / case_id
        if args.case_artifact_root is not None
        else generation_dir / "cases" / case_id
    )
    build_context_dir = (
        args.build_context_root / repo_slug(repo) / case_id
        if args.build_context_root is not None
        else artifact_dir / "build_context"
    )
    repo_clone = normalized_repo_clone(args.project_root, repo)
    exploration_worktree = (
        EXPLORATION_WORKTREE_ROOT / args.image_prefix / case_id
    )
    if not (repo_clone / ".git").exists():
        raise FileNotFoundError(repo_clone)
    if args.force:
        clear_case(artifact_dir, build_context_dir)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / "logs").mkdir(exist_ok=True)
    (artifact_dir / "attempts").mkdir(exist_ok=True)

    gold_patch = str(row.get("gold_patch") or "")
    if not gold_patch.strip():
        raise ValueError(f"{case_id} has an empty gold patch")
    (artifact_dir / "gold.patch").write_text(
        gold_patch,
        encoding="utf-8",
        newline="\n",
    )

    image_name = case_owned_image_name(repo, number, args.image_prefix)
    case_json = {
        "repo": repo,
        "case_id": case_id,
        "number": number,
        "base_sha": base,
        "repo_template_import_path": template_spec,
        "case_owned_image_name": image_name,
        "artifact_dir": str(artifact_dir),
        "build_context_dir": str(build_context_dir),
        "normalized_repo_clone": str(repo_clone),
        "exploration_worktree": str(exploration_worktree),
        "local_executor": str(args.project_root / "scripts/run_hwe_case_local.py"),
        "gold_patch": str(artifact_dir / "gold.patch"),
        "source_metadata": source_metadata(row),
    }
    (artifact_dir / "case.json").write_text(
        json.dumps(case_json, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    repo_prompt = prompt_path.read_text(encoding="utf-8")
    prompt = prompt_for_case(
        project_root=args.project_root,
        common_prompt=common_prompt,
        repo_prompt=repo_prompt,
        row=row,
        repo=repo,
        case_id=case_id,
        base=base,
        template_spec=template_spec,
        profiles=load_template_profiles(args.project_root, template_spec),
        artifact_dir=artifact_dir,
        build_context_dir=build_context_dir,
        repo_clone=repo_clone,
        exploration_worktree=exploration_worktree,
        max_text_chars=args.max_text_chars,
        case_build_timeout=args.case_build_timeout,
        image_prefix=args.image_prefix,
    )
    return {
        "repo": repo,
        "number": number,
        "case_id": case_id,
        "base_sha": base,
        "artifact_dir": artifact_dir,
        "normalized_repo_clone": repo_clone,
        "exploration_worktree": exploration_worktree,
        "result_path": artifact_dir / "result.json",
        "template_spec": template_spec,
        "prompt": prompt,
    }


def clean_json_text(text: str) -> str:
    stripped = text.strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", stripped, re.I)
    if fenced:
        stripped = fenced.group(1).strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped
    match = re.search(r"\{[\s\S]*\}", stripped)
    return match.group(0) if match else stripped


def parse_json_object(path: Path) -> dict[str, Any] | None:
    if not path.exists() or not path.read_text(encoding="utf-8").strip():
        return None
    data = json.loads(clean_json_text(path.read_text(encoding="utf-8")))
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not contain a JSON object")
    return data


def extract_usage(path: Path) -> dict[str, Any] | None:
    usage = None
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "turn.completed" and isinstance(
                event.get("usage"),
                dict,
            ):
                usage = event["usage"]
    return usage


def recover_accepted_result(task: dict[str, Any]) -> dict[str, Any] | None:
    artifact_dir = task["artifact_dir"]
    execution_path = artifact_dir / "logs" / "local_execution.json"
    if not execution_path.is_file():
        return None
    execution = json.loads(execution_path.read_text(encoding="utf-8"))
    if execution.get("accepted") is not True:
        return None
    stages = {
        stage.get("name"): stage
        for stage in execution.get("stages") or []
        if isinstance(stage, dict)
    }
    expected = {
        "base_test": "fail",
        "base_regression": "pass",
        "gold_test": "pass",
        "gold_regression": "pass",
    }
    if any(
        stages.get(name, {}).get("passed") is not True
        or stages.get(name, {}).get("result") != result
        for name, result in expected.items()
    ):
        return None
    scripts = {}
    for field, filename in (
        ("prepare_script", "prepare_script.sh"),
        ("test_script", "test.sh"),
        ("regression_script", "regression.sh"),
    ):
        path = artifact_dir / filename
        if not path.is_file():
            return None
        scripts[field] = path.read_text(encoding="utf-8")
    return {
        "status": "success",
        "repo": task["repo"],
        "case_id": task["case_id"],
        "number": task["number"],
        "base_sha": task["base_sha"],
        "profile": execution["profile"],
        "prepared_image": execution["image_name"],
        "prepared_runtime": execution["prepared_runtime"],
        "workdir": execution["workdir"],
        **scripts,
        "base_test_signature": stages["base_test"]["signature"],
        "gold_test_signature": stages["gold_test"]["signature"],
        "prepare_result": execution["prepare_result"],
        "base_test_result": stages["base_test"]["result"],
        "base_regression_result": stages["base_regression"]["result"],
        "gold_test_result": stages["gold_test"]["result"],
        "gold_regression_result": stages["gold_regression"]["result"],
        "logs": execution["logs"],
        "failure": None,
        "notes": [
            "Recovered deterministically from an accepted local_execution.json "
            "after the model worker omitted result.json."
        ],
    }


@with_exploration_worktree_lifecycle
def run_codex(
    task: dict[str, Any],
    args: argparse.Namespace,
) -> dict[str, Any]:
    case_id = task["case_id"]
    prompt_path = args.output_dir / "prompts" / f"{case_id}.prompt.md"
    log_path = args.output_dir / "codex_logs" / f"{case_id}.jsonl"
    stderr_path = args.output_dir / "codex_logs" / f"{case_id}.stderr.log"
    last_path = args.output_dir / "last_messages" / f"{case_id}.txt"
    prompt_path.write_text(task["prompt"], encoding="utf-8")

    if args.dry_run:
        return {
            "runner_status": "dry_run",
            "codex_exit": 0,
            "result": {"status": "dry_run"},
            "prompt_path": str(prompt_path),
            "log_path": str(log_path),
            "stderr_path": str(stderr_path),
            "last_message_path": str(last_path),
            "usage": None,
            "duration_sec": 0.0,
            "parse_error": "",
        }

    cmd = [
        args.codex_bin,
        "exec",
        "--json",
        "--strict-config",
        "--skip-git-repo-check",
        "--cd",
        str(args.project_root),
        "--output-last-message",
        str(last_path),
        "-",
    ]
    env = os.environ.copy()
    env["CODEX_HOME"] = str(args.codex_home)
    env["HWE_CASE_BUILD_TIMEOUT"] = str(args.case_build_timeout)
    env["HWE_RUN_ID"] = args.image_prefix
    env.setdefault("NO_PROXY", "127.0.0.1,localhost,10.0.0.0/8,.svc,.cluster.local")
    env.setdefault("no_proxy", env["NO_PROXY"])

    started = time.time()
    with log_path.open("w", encoding="utf-8") as stdout, stderr_path.open(
        "w",
        encoding="utf-8",
    ) as stderr:
        proc = subprocess.run(
            cmd,
            input=task["prompt"],
            text=True,
            cwd=args.project_root,
            env=env,
            stdout=stdout,
            stderr=stderr,
            timeout=args.timeout_sec,
        )

    parse_error = ""
    try:
        result = parse_json_object(task["result_path"])
    except Exception as exc:
        result = None
        parse_error = f"result_json_parse_error:{type(exc).__name__}:{exc}"
    if result is None:
        try:
            result = parse_json_object(last_path)
            if result is not None:
                task["result_path"].write_text(
                    json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)
                    + "\n",
                    encoding="utf-8",
                )
        except Exception as exc:
            parse_error = parse_error or (
                f"last_message_parse_error:{type(exc).__name__}:{exc}"
            )
    if result is None:
        result = recover_accepted_result(task)
        if result is not None:
            task["result_path"].write_text(
                json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)
                + "\n",
                encoding="utf-8",
            )
            parse_error = ""

    status = str(result.get("status") or "") if isinstance(result, dict) else ""
    if status == "success":
        runner_status = "success"
    elif status in TERMINAL_STATUSES:
        runner_status = "completed"
    else:
        runner_status = "error"
    return {
        "runner_status": runner_status,
        "codex_exit": proc.returncode,
        "result": result,
        "prompt_path": str(prompt_path),
        "log_path": str(log_path),
        "stderr_path": str(stderr_path),
        "last_message_path": str(last_path),
        "usage": extract_usage(log_path),
        "duration_sec": round(time.time() - started, 3),
        "parse_error": parse_error,
    }


def filter_rows(
    rows: list[dict[str, Any]],
    args: argparse.Namespace,
) -> list[dict[str, Any]]:
    repos = set(args.repo or [])
    numbers = set(args.only_number or [])
    case_ids = set(args.only_case_id or [])
    selected = []
    for row in rows:
        try:
            repo = row_repo(row)
            number = row_number(row)
            case_id = case_id_for(row)
        except (TypeError, ValueError):
            continue
        if repos and repo not in repos:
            continue
        if numbers and number not in numbers:
            continue
        if case_ids and case_id not in case_ids:
            continue
        selected.append(row)
        if args.limit is not None and len(selected) >= args.limit:
            break
    return selected


def existing_case_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {
        str(row.get("case_id"))
        for row in read_jsonl(path)
        if row.get("case_id")
    }


def remove_cases_from_jsonl(path: Path, case_ids: set[str]) -> None:
    if not path.exists():
        return
    kept = [
        row
        for row in read_jsonl(path)
        if str(row.get("case_id") or "") not in case_ids
    ]
    with path.open("w", encoding="utf-8") as handle:
        for row in kept:
            write_jsonl(handle, row)


def worker_limit(args: argparse.Namespace) -> int:
    if args.worker_limit_file is None:
        return args.workers
    value = int(args.worker_limit_file.read_text(encoding="utf-8").strip())
    if not 1 <= value <= args.workers:
        raise ValueError(
            f"worker limit must be between 1 and {args.workers}: {value}"
        )
    return value


def write_progress(
    path: Path,
    stats: Counter,
    total: int,
    started: float,
    args: argparse.Namespace,
) -> None:
    payload = {
        "input": str(args.input),
        "output_dir": str(args.output_dir),
        "processed": stats["processed"],
        "total_to_run": total,
        "elapsed_sec": round(time.time() - started, 3),
        "workers": args.workers,
        "worker_limit": worker_limit(args),
        "worker_limit_file": (
            str(args.worker_limit_file) if args.worker_limit_file else None
        ),
        "max_workers_per_repo": args.max_workers_per_repo,
        "case_build_timeout": args.case_build_timeout,
        "image_prefix": args.image_prefix,
        "run_model": args.run_model,
        "run_scope": args.run_scope,
        "gpt_reference_sources": [
            str(path) for path in (args.gpt_reference_source or [])
        ],
        "gpt_reference_target": (
            str(args.gpt_reference_target) if args.gpt_reference_target else None
        ),
        "counts": dict(stats),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    args = parse_args()
    if args.workers < 1:
        raise ValueError("--workers must be positive")
    if args.max_workers_per_repo < 1:
        raise ValueError("--max-workers-per-repo must be positive")
    if args.case_build_timeout < 1:
        raise ValueError("--case-build-timeout must be positive")
    args.project_root = args.project_root.resolve()
    if args.output_dir is None:
        if len(args.repo or []) != 1:
            raise ValueError(
                "--output-dir is required unless exactly one --repo is supplied"
            )
        args.output_dir = case_run_dir(
            args.project_root / "profile_runs",
            args.repo[0],
        )
        if not args.image_prefix:
            args.image_prefix = args.run_model
    args.output_dir = args.output_dir.resolve()
    if args.image_prefix:
        args.image_prefix = sanitize(args.image_prefix).lower()
    else:
        args.image_prefix = hashlib.sha256(
            str(args.output_dir.parent).encode()
        ).hexdigest()[:10]
    args.codex_home = args.codex_home.resolve()
    prepare_gpt_references(args)
    if args.case_artifact_root is not None:
        args.case_artifact_root = args.case_artifact_root.resolve()
    if args.build_context_root is not None:
        args.build_context_root = args.build_context_root.resolve()
    if args.worker_limit_file is not None:
        args.worker_limit_file = args.worker_limit_file.resolve()
        worker_limit(args)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name in ("prompts", "codex_logs", "last_messages"):
        (args.output_dir / name).mkdir(exist_ok=True)

    common_prompt = resolve_project_path(
        args.project_root,
        args.common_prompt,
    ).read_text(encoding="utf-8")

    results_path = args.output_dir / "results.jsonl"
    errors_path = args.output_dir / "errors.jsonl"
    progress_path = args.output_dir / "progress.json"
    selected_rows = filter_rows(read_jsonl(args.input), args)

    tasks = []
    materialize_errors = []
    for row in selected_rows:
        try:
            tasks.append(
                materialize_case(
                    row,
                    args,
                    common_prompt,
                )
            )
        except Exception as exc:
            materialize_errors.append(
                {
                    "repo": row.get("repo"),
                    "number": row.get("number"),
                    "stage": "materialize_case",
                    "error": f"{type(exc).__name__}:{exc}",
                }
            )

    force_ids = {task["case_id"] for task in tasks} if args.force else set()
    if force_ids:
        remove_cases_from_jsonl(results_path, force_ids)
        remove_cases_from_jsonl(errors_path, force_ids)
    done = existing_case_ids(results_path)
    runnable = [task for task in tasks if task["case_id"] not in done]
    if not args.dry_run:
        for task in runnable:
            task["result_path"].unlink(missing_ok=True)

    with (args.output_dir / "inputs.jsonl").open("w", encoding="utf-8") as handle:
        for task in tasks:
            write_jsonl(
                handle,
                {
                    "repo": task["repo"],
                    "number": task["number"],
                    "case_id": task["case_id"],
                    "base_sha": task["base_sha"],
                    "artifact_dir": str(task["artifact_dir"]),
                    "normalized_repo_clone": str(task["normalized_repo_clone"]),
                    "exploration_worktree": str(task["exploration_worktree"]),
                    "result_path": str(task["result_path"]),
                    "template_spec": task["template_spec"],
                },
            )

    stats = Counter()
    stats["selected"] = len(selected_rows)
    stats["materialized"] = len(tasks)
    stats["skipped_existing"] = len(tasks) - len(runnable)
    lock = threading.Lock()
    started = time.time()

    with errors_path.open("a", encoding="utf-8") as errors_handle:
        for error in materialize_errors:
            write_jsonl(errors_handle, error)
            stats["materialize_error"] += 1

    def run_one(task: dict[str, Any]) -> dict[str, Any]:
        try:
            run = run_codex(task, args)
            result = run["result"]
            return {
                "repo": task["repo"],
                "number": task["number"],
                "case_id": task["case_id"],
                "base_sha": task["base_sha"],
                "artifact_dir": str(task["artifact_dir"]),
                "result_path": str(task["result_path"]),
                "runner_status": run["runner_status"],
                "case_status": (
                    result.get("status") if isinstance(result, dict) else None
                ),
                "codex_exit": run["codex_exit"],
                "duration_sec": run["duration_sec"],
                "prompt_path": run["prompt_path"],
                "log_path": run["log_path"],
                "stderr_path": run["stderr_path"],
                "last_message_path": run["last_message_path"],
                "parse_error": run["parse_error"],
                "usage": run["usage"],
                "result": result,
            }
        except subprocess.TimeoutExpired as exc:
            error = f"TimeoutExpired after {exc.timeout}s"
        except Exception as exc:
            error = f"{type(exc).__name__}:{exc}"
        return {
            "repo": task["repo"],
            "number": task["number"],
            "case_id": task["case_id"],
            "base_sha": task["base_sha"],
            "artifact_dir": str(task["artifact_dir"]),
            "result_path": str(task["result_path"]),
            "runner_status": "error",
            "case_status": None,
            "error": error,
            "result": None,
        }

    with results_path.open("a", encoding="utf-8") as results_handle, errors_path.open(
        "a",
        encoding="utf-8",
    ) as errors_handle:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=args.workers,
        ) as executor:
            queues: dict[str, deque[dict[str, Any]]] = {}
            for task in runnable:
                queues.setdefault(task["repo"], deque()).append(task)
            repo_order = deque(queues)
            active_by_repo: Counter[str] = Counter()
            futures: dict[concurrent.futures.Future[dict[str, Any]], str] = {}

            def submit_available() -> None:
                limit = worker_limit(args)
                while len(futures) < limit:
                    selected_repo = None
                    for _ in range(len(repo_order)):
                        repo = repo_order[0]
                        repo_order.rotate(-1)
                        if (
                            queues[repo]
                            and active_by_repo[repo] < args.max_workers_per_repo
                        ):
                            selected_repo = repo
                            break
                    if selected_repo is None:
                        return
                    task = queues[selected_repo].popleft()
                    future = executor.submit(run_one, task)
                    futures[future] = selected_repo
                    active_by_repo[selected_repo] += 1
                    stats["max_active_workers_observed"] = max(
                        stats["max_active_workers_observed"],
                        len(futures),
                    )
                    repo_stat = (
                        "max_active_repo_" + repo_slug(selected_repo)
                    )
                    stats[repo_stat] = max(
                        stats[repo_stat],
                        active_by_repo[selected_repo],
                    )

            submit_available()
            while futures:
                completed, _ = concurrent.futures.wait(
                    futures,
                    timeout=2 if args.worker_limit_file else None,
                    return_when=concurrent.futures.FIRST_COMPLETED,
                )
                for future in completed:
                    repo = futures.pop(future)
                    active_by_repo[repo] -= 1
                    row = future.result()
                    with lock:
                        stats["processed"] += 1
                        stats[f"runner_{row['runner_status']}"] += 1
                        if row.get("case_status"):
                            stats[f"case_{row['case_status']}"] += 1
                        if row["runner_status"] == "error":
                            write_jsonl(errors_handle, row)
                        else:
                            write_jsonl(results_handle, row)
                        if (
                            stats["processed"] % args.progress_every == 0
                            or stats["processed"] == len(runnable)
                        ):
                            write_progress(
                                progress_path,
                                stats,
                                len(runnable),
                                started,
                                args,
                            )
                submit_available()

    write_progress(progress_path, stats, len(runnable), started, args)
    result_rows = read_jsonl(results_path) if results_path.exists() else []
    summary = {
        "input": str(args.input),
        "output_dir": str(args.output_dir),
        "result_rows": len(result_rows),
        "case_status_counts": dict(
            Counter(str(row.get("case_status") or "") for row in result_rows)
        ),
        "runner_status_counts": dict(
            Counter(str(row.get("runner_status") or "") for row in result_rows)
        ),
        "stats": dict(stats),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    (args.output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 1 if stats["runner_error"] or stats["materialize_error"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
