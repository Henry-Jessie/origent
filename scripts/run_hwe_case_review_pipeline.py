#!/usr/bin/env python3
from __future__ import annotations

import argparse
import concurrent.futures
import fcntl
import json
import subprocess
import threading
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any, TextIO

import reverify_hwe_case_local as reverify


DEFAULT_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Independently reverify every successful HWE generation result.",
    )
    parser.add_argument("--generation-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--project-root", type=Path, default=DEFAULT_PROJECT_ROOT)
    parser.add_argument(
        "--local-executor",
        type=Path,
        default=Path("scripts/run_hwe_case_local.py"),
    )
    parser.add_argument("--build-context-root", type=Path)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--max-workers-per-repo", type=int, default=3)
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    parser.add_argument("--build-timeout", type=int, default=7200)
    parser.add_argument("--stage-timeout", type=int, default=1200)
    return parser.parse_args()


def case_id(row: dict[str, Any]) -> str:
    value = reverify.case_id(row)
    if not value:
        raise ValueError("missing case_id")
    return value


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def rows_by_case_id(path: Path) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for row in read_jsonl(path):
        cid = case_id(row)
        if cid in rows:
            raise ValueError(f"duplicate case_id {cid!r} in {path}")
        rows[cid] = row
    return rows


def write_json(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        "".join(
            json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows
        ),
        encoding="utf-8",
    )
    temporary.replace(path)


def append_jsonl(handle: TextIO, row: dict[str, Any]) -> None:
    handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    handle.flush()


def is_success(row: dict[str, Any]) -> bool:
    status = row.get("case_status") or (row.get("result") or {}).get("status")
    return status == "success"


def run_one(
    row: dict[str, Any],
    args: SimpleNamespace,
    repo_limits: dict[str, threading.Semaphore],
) -> tuple[dict[str, Any], dict[str, Any]]:
    repo = str(row.get("repo") or (row.get("result") or {}).get("repo"))
    with repo_limits[repo]:
        try:
            result = reverify.run_case(row, args=args)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            result = {
                "accepted": False,
                "case_id": case_id(row),
                "reject_reasons": [f"{type(exc).__name__}:{exc}"],
            }
    output = dict(row)
    output["reverify"] = result
    return output, result


def main() -> int:
    args = parse_args()
    if args.workers < 1:
        raise ValueError("--workers must be positive")
    if args.max_workers_per_repo < 1:
        raise ValueError("--max-workers-per-repo must be positive")

    generation_dir = args.generation_dir.resolve()
    results_path = generation_dir / "results.jsonl"
    summary_path = generation_dir / "summary.json"
    if not summary_path.is_file():
        raise ValueError(f"generation is not complete: {summary_path}")

    output_dir = args.output_dir.resolve()
    reverify_dir = output_dir / "reverify"
    reverify_dir.mkdir(parents=True, exist_ok=True)
    lock_handle = (output_dir / "review_pipeline.lock").open("w", encoding="utf-8")
    fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

    generated = rows_by_case_id(results_path)
    candidates = {
        cid: row for cid, row in generated.items() if is_success(row)
    }
    candidate_path = output_dir / "review_candidates.jsonl"
    write_jsonl(candidate_path, list(candidates.values()))

    kept_path = reverify_dir / "reverify_kept.jsonl"
    rejected_path = reverify_dir / "reverify_rejected.jsonl"
    kept = rows_by_case_id(kept_path)
    rejected = rows_by_case_id(rejected_path)
    if set(kept) & set(rejected):
        raise ValueError("case_id present in both reverify outputs")
    reviewed = set(kept) | set(rejected)
    unknown = reviewed - set(candidates)
    if unknown:
        raise ValueError(f"reviewed non-success cases: {sorted(unknown)[:3]}")

    pending = [row for cid, row in candidates.items() if cid not in reviewed]
    project_root = args.project_root.resolve()
    local_executor = (
        args.local_executor.resolve()
        if args.local_executor.is_absolute()
        else (project_root / args.local_executor).resolve()
    )
    build_context_root = (
        args.build_context_root.resolve()
        if args.build_context_root
        else output_dir / "build_contexts" / "reverify"
    )
    reverify_args = SimpleNamespace(
        project_root=project_root,
        local_executor=local_executor,
        build_context_root=build_context_root,
        output_dir=reverify_dir,
        build_timeout=args.build_timeout,
        stage_timeout=args.stage_timeout,
        force=False,
    )
    repos = {
        str(row.get("repo") or (row.get("result") or {}).get("repo"))
        for row in pending
    }
    repo_limits = {
        repo: threading.Semaphore(args.max_workers_per_repo) for repo in repos
    }
    progress_path = output_dir / "review_progress.json"
    started = time.time()

    def progress(outstanding: int) -> None:
        running = min(outstanding, args.workers)
        remaining = len(candidates) - len(kept) - len(rejected)
        write_json(
            progress_path,
            {
                "generation_dir": str(generation_dir),
                "selection": {
                    "generated_rows": len(generated),
                    "success_candidates": len(candidates),
                },
                "reverify": {
                    "kept": len(kept),
                    "rejected": len(rejected),
                    "running": running,
                    "pending": max(0, remaining - running),
                    "workers": args.workers,
                    "max_workers_per_repo": args.max_workers_per_repo,
                },
                "elapsed_sec": round(time.time() - started, 3),
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            },
        )

    progress(0)
    with kept_path.open("a", encoding="utf-8", buffering=1) as kept_handle, rejected_path.open(
        "a", encoding="utf-8", buffering=1
    ) as rejected_handle, concurrent.futures.ThreadPoolExecutor(
        max_workers=args.workers
    ) as executor:
        futures = {
            executor.submit(run_one, row, reverify_args, repo_limits): case_id(row)
            for row in pending
        }
        progress(len(futures))
        for future in concurrent.futures.as_completed(futures):
            cid = futures[future]
            output, result = future.result()
            if result["accepted"]:
                append_jsonl(kept_handle, output)
                kept[cid] = output
            else:
                append_jsonl(rejected_handle, output)
                rejected[cid] = output
            progress(sum(not item.done() for item in futures))

    reason_counts = Counter(
        reason
        for row in rejected.values()
        for reason in row.get("reverify", {}).get("reject_reasons", [])
    )
    reverify_summary = {
        "inputs": [str(candidate_path)],
        "outputs": {
            "kept": str(kept_path),
            "rejected": str(rejected_path),
            "case_logs": str(reverify_dir / "cases"),
        },
        "policy": "reverify every generation result whose case_status is success",
        "stats": {
            "generated_rows": len(generated),
            "selected_rows": len(candidates),
            "kept": len(kept),
            "rejected": len(rejected),
            **{f"reject_{key}": value for key, value in reason_counts.items()},
        },
    }
    write_json(reverify_dir / "reverify_summary.json", reverify_summary)
    review_summary = {
        "generation_dir": str(generation_dir),
        "selection": {
            "policy": "case_status=success",
            "output": str(candidate_path),
            "generated_rows": len(generated),
            "selected_rows": len(candidates),
        },
        "reverify": reverify_summary,
    }
    write_json(output_dir / "review_summary.json", review_summary)
    print(json.dumps(review_summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
