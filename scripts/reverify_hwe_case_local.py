#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from hwe_run_paths import repository_dir

DEFAULT_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rebuild HWE prepared baselines and repeat all four stages in fresh local Docker containers.",
    )
    parser.add_argument(
        "--input",
        nargs="+",
        required=True,
        type=Path,
        help="mechanical_kept.jsonl files or directories containing that file",
    )
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--project-root", type=Path, default=DEFAULT_PROJECT_ROOT)
    parser.add_argument(
        "--local-executor",
        type=Path,
        default=Path("scripts/run_hwe_case_local.py"),
    )
    parser.add_argument(
        "--build-context-root",
        type=Path,
    )
    parser.add_argument("--only-case-id", action="append")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--build-timeout", type=int, default=1800)
    parser.add_argument("--stage-timeout", type=int, default=1200)
    parser.add_argument("--force", action="store_true")
    return parser.parse_args()


def input_path(path: Path) -> Path:
    return path / "mechanical_kept.jsonl" if path.is_dir() else path


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def python_name(value: str) -> str:
    name = re.sub(r"[^a-z0-9_]+", "_", value.lower()).strip("_")
    if not name:
        raise ValueError(f"cannot derive Python name from {value!r}")
    if name[0].isdigit():
        name = "repo_" + name
    return name


def resolve_template_spec(project_root: Path, repo: str) -> str:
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
    return f"harness.repos.{templates[0].parent.name}.{slug}:template"


def case_id(row: dict[str, Any]) -> str:
    return str(row.get("case_id") or row.get("result", {}).get("case_id") or "")


def safe_image_name(result: dict[str, Any]) -> str:
    repo_name = str(result["repo"]).rsplit("/", 1)[-1].lower()
    number = int(result["number"])
    digest_source = "\0".join(
        [
            str(result["case_id"]),
            str(result["base_sha"]),
            str(result["profile"]),
            str(result["prepare_script"]),
            str(result["test_script"]),
            str(result["regression_script"]),
        ]
    )
    digest = hashlib.sha256(digest_source.encode()).hexdigest()[:8]
    stem = re.sub(r"[^a-z0-9-]", "-", f"hwe-rv-{repo_name}-p{number}-{digest}")
    return f"{stem}:v1"


def write_case_files(case_dir: Path, row: dict[str, Any]) -> None:
    result = row["result"]
    source_gold = Path(str(row["artifact_dir"])) / "gold.patch"
    if not source_gold.is_file():
        raise FileNotFoundError(source_gold)
    (case_dir / "prepare_script.sh").write_text(
        str(result["prepare_script"]),
        encoding="utf-8",
    )
    (case_dir / "test.sh").write_text(str(result["test_script"]), encoding="utf-8")
    (case_dir / "regression.sh").write_text(
        str(result["regression_script"]),
        encoding="utf-8",
    )
    shutil.copyfile(source_gold, case_dir / "gold.patch")


def run_case(
    row: dict[str, Any],
    *,
    args: argparse.Namespace,
) -> dict[str, Any]:
    result = row.get("result")
    if not isinstance(result, dict):
        raise ValueError("missing result")
    cid = case_id(row)
    repo = str(result["repo"])
    template_spec = resolve_template_spec(args.project_root, repo)

    case_dir = args.output_dir / "cases" / cid
    result_path = case_dir / "reverify_result.json"
    if result_path.is_file() and not args.force:
        return json.loads(result_path.read_text(encoding="utf-8"))
    if args.force and case_dir.exists():
        shutil.rmtree(case_dir)
    case_dir.mkdir(parents=True, exist_ok=True)
    write_case_files(case_dir, row)

    image_name = safe_image_name(result)
    context_dir = args.build_context_root / cid if args.build_context_root is not None else case_dir / "build_context"
    execution_path = case_dir / "local_execution.json"
    cmd = [
        "python3",
        str(args.local_executor),
        "--project-root",
        str(args.project_root),
        "--artifact-dir",
        str(case_dir),
        "--template",
        template_spec,
        "--profile",
        str(result["profile"]),
        "--base-commit",
        str(result["base_sha"]),
        "--image-name",
        image_name,
        "--build-context-dir",
        str(context_dir),
        "--base-test-signature",
        str(result["base_test_signature"]),
        "--gold-test-signature",
        str(result["gold_test_signature"]),
        "--output-json",
        str(execution_path),
        "--build-timeout",
        str(args.build_timeout),
        "--stage-timeout",
        str(args.stage_timeout),
    ]
    proc = subprocess.run(
        cmd,
        cwd=args.project_root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    (case_dir / "executor.log").write_text(proc.stdout, encoding="utf-8")
    if not execution_path.is_file():
        raise RuntimeError("local executor did not write its result")
    execution = json.loads(execution_path.read_text(encoding="utf-8"))
    accepted = (
        proc.returncode == 0
        and execution.get("accepted") is True
    )
    prepared_head = execution.get("prepared_head")
    if accepted and not prepared_head:
        raise RuntimeError("accepted execution is missing prepared_head")
    stages = execution.get("stages") or []
    reject_reasons = [
        f"{stage['name']}_mismatch" for stage in stages if not stage.get("passed")
    ]
    if not accepted and not reject_reasons:
        failure = execution.get("failure") or {}
        reject_reasons = [
            f"{failure.get('stage', 'local_executor')}:{failure.get('reason', 'failed')}"
        ]
    output = {
        "accepted": accepted,
        "case_id": cid,
        "repo": repo,
        "number": result["number"],
        "base_sha": result["base_sha"],
        "profile": result["profile"],
        "prepared_runtime": "local_docker",
        "container_resources": execution.get("container_resources"),
        "rebuilt_image": image_name,
        "context_dir": str(context_dir),
        "metadata": execution.get("metadata"),
        "prepared_head": prepared_head,
        "prepare_result": execution.get("prepare_result"),
        "stages": stages,
        "logs": execution.get("logs"),
        "reject_reasons": reject_reasons,
    }
    result_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output


def select_rows(
    rows: list[dict[str, Any]],
    *,
    only_case_ids: set[str],
    limit: int | None,
) -> list[dict[str, Any]]:
    selected = []
    for row in rows:
        if only_case_ids and case_id(row) not in only_case_ids:
            continue
        selected.append(row)
        if limit is not None and len(selected) >= limit:
            break
    return selected


def main() -> int:
    args = parse_args()
    args.project_root = args.project_root.resolve()
    args.local_executor = (
        args.local_executor.resolve()
        if args.local_executor.is_absolute()
        else (args.project_root / args.local_executor).resolve()
    )
    if args.build_context_root is not None:
        args.build_context_root = args.build_context_root.resolve()

    rows = []
    input_files = []
    for raw in args.input:
        path = input_path(raw)
        input_files.append(str(path))
        rows.extend(read_jsonl(path))
    selected = select_rows(
        rows,
        only_case_ids=set(args.only_case_id or []),
        limit=args.limit,
    )
    if args.output_dir is None:
        repositories = {str(row["result"]["repo"]).lower() for row in selected}
        if len(repositories) != 1:
            raise ValueError("--output-dir is required unless the input selects one repository")
        args.output_dir = repository_dir(args.project_root / "profile_runs", repositories.pop()) / "reverify"
    args.output_dir.mkdir(parents=True, exist_ok=True)

    kept = []
    rejected = []
    stats: Counter[str] = Counter()
    stats["input_rows"] = len(rows)
    stats["selected_rows"] = len(selected)
    for row in selected:
        try:
            reverify = run_case(row, args=args)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            reverify = {
                "accepted": False,
                "case_id": case_id(row),
                "reject_reasons": [f"{type(exc).__name__}:{exc}"],
            }
        output_row = dict(row)
        output_row["reverify"] = reverify
        if reverify["accepted"]:
            kept.append(output_row)
            stats["kept"] += 1
        else:
            rejected.append(output_row)
            stats["rejected"] += 1
            for reason in reverify.get("reject_reasons", []):
                stats[f"reject_{reason}"] += 1

    kept_path = args.output_dir / "reverify_kept.jsonl"
    rejected_path = args.output_dir / "reverify_rejected.jsonl"
    summary_path = args.output_dir / "reverify_summary.json"
    write_jsonl(kept_path, kept)
    write_jsonl(rejected_path, rejected)
    summary = {
        "inputs": input_files,
        "outputs": {
            "kept": str(kept_path),
            "rejected": str(rejected_path),
            "summary": str(summary_path),
            "case_logs": str(args.output_dir / "cases"),
        },
        "policy": "rebuild prepared image and repeat four stages in fresh local Docker containers",
        "stats": dict(stats),
    }
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
