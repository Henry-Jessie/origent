#!/usr/bin/env python3
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Any

from hwe_psgen_inputs import is_prepared_head
from hwe_run_paths import final_repo_dir


DEFAULT_PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = os.environ.get("ORIGENT_PSGEN_MODEL", "")
DEFAULT_GEN_PROMPT = Path("prompts/psgen/hwe_psgen_gen.md")
DEFAULT_VERIFY_PROMPT = Path("prompts/psgen/hwe_psgen_verify.md")
ACCEPTED_VERIFY_STATUSES = {"approved", "revised"}
MAX_WORKERS = 20
ANCHOR_SOURCES = {"issue", "pr_body", "inferred"}
EXPECTED_STAGE_RESULTS = {
    "base_test": "fail",
    "base_regression": "pass",
    "gold_test": "pass",
    "gold_regression": "pass",
}

HARD_LEAK_PATTERNS = {
    "commit_hash": re.compile(
        r"\b(?:commit(?:\s+hash)?|sha(?:-?1)?)\s*[:=]?\s*[0-9a-f]{7,40}\b",
        re.IGNORECASE,
    ),
    "pr_or_issue_reference": re.compile(
        r"\b(?:PR|pull request|issue)\s*#?\d+\b",
        re.IGNORECASE,
    ),
    "diff_marker": re.compile(r"(?m)^(?:diff --git|@@|\+\+\+|---)(?:\s|$)"),
    "artifact_name": re.compile(
        r"\b(?:gold\.patch|result\.json|case\.json|prepare_script\.sh|"
        r"test\.sh|regression\.sh|local_execution\.json)\b",
        re.IGNORECASE,
    ),
    "artifact_path": re.compile(r"(?:/home/|/workspace/|/tmp/|case_artifacts/)", re.IGNORECASE),
    "verifier_signature": re.compile(r"\bHWE_[A-Z0-9_:-]+\b", re.IGNORECASE),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate and independently verify HWE problem statements with Codex.",
    )
    parser.add_argument("action", choices=["gen", "verify", "all"])
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Generation-success or independently reverified JSONL.",
    )
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument(
        "--final-root",
        type=Path,
        help="Optional profile_runs/final root where accepted.jsonl links to verified.jsonl.",
    )
    parser.add_argument("--project-root", type=Path, default=DEFAULT_PROJECT_ROOT)
    parser.add_argument("--codex-home", required=True, type=Path)
    parser.add_argument("--codex-bin", default="codex")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--gen-prompt", type=Path, default=DEFAULT_GEN_PROMPT)
    parser.add_argument("--verify-prompt", type=Path, default=DEFAULT_VERIFY_PROMPT)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument(
        "--worker-limit-file",
        type=Path,
        help="Optional file containing the current target concurrency (1..--workers).",
    )
    parser.add_argument("--timeout-sec", type=int, default=3600)
    parser.add_argument("--max-rounds", type=int, default=3)
    parser.add_argument("--max-source-chars", type=int, default=16000)
    parser.add_argument("--repo", action="append", default=[])
    parser.add_argument("--only-case-id", action="append", default=[])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--progress-every", type=int, default=5)
    return parser.parse_args()


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object: {path}")
    return data


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"expected object at {path}:{line_number}")
            rows.append(row)
    return rows


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def compact_text(value: Any, max_chars: int) -> str:
    text = str(value or "")
    if len(text) <= max_chars:
        return text
    half = max_chars // 2
    return text[:half] + "\n\n[TRUNCATED MIDDLE]\n\n" + text[-half:]


def row_repo(row: dict[str, Any]) -> str:
    repo = row.get("repo") or (row.get("result") or {}).get("repo")
    if not isinstance(repo, str) or "/" not in repo:
        raise ValueError("missing owner/repository")
    return repo


def row_number(row: dict[str, Any]) -> int:
    value = row.get("number") or (row.get("result") or {}).get("number")
    if value is None:
        raise ValueError("missing PR number")
    return int(value)


def row_case_id(row: dict[str, Any]) -> str:
    value = row.get("case_id") or (row.get("result") or {}).get("case_id")
    if not isinstance(value, str) or not value:
        raise ValueError("missing case_id")
    return value


def row_base_sha(row: dict[str, Any]) -> str:
    value = row.get("base_sha") or (row.get("result") or {}).get("base_sha")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", value):
        raise ValueError("missing 40-hex base commit")
    return value.lower()


def row_artifact_dir(row: dict[str, Any]) -> Path:
    value = row.get("artifact_dir")
    if not isinstance(value, str) or not value:
        raise ValueError("missing artifact_dir")
    path = Path(value).resolve()
    if not path.is_dir():
        raise FileNotFoundError(path)
    return path


def _prepared_head_candidate(value: Any, label: str) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    head = str(value).strip()
    if not is_prepared_head(head):
        raise ValueError(f"invalid prepared_head in {label}")
    return head.lower()


def validate_generation_success(
    row: dict[str, Any], *, require_prepared_head: bool = True
) -> dict[str, Any]:
    case_id = row_case_id(row)
    if row.get("case_status") != "success" or row.get("runner_status") != "success":
        raise ValueError(f"input row is not a generation success: {case_id}")
    result = row.get("result")
    if not isinstance(result, dict) or result.get("status") != "success":
        raise ValueError(f"missing successful generation result: {case_id}")
    if result.get("prepare_result") != "pass" or result.get("failure") is not None:
        raise ValueError(f"generation preparation failed: {case_id}")
    for stage, expected in EXPECTED_STAGE_RESULTS.items():
        if result.get(f"{stage}_result") != expected:
            raise ValueError(f"generation stage mismatch for {case_id}: {stage}")

    artifact_dir = row_artifact_dir(row)
    execution = read_json(artifact_dir / "logs" / "local_execution.json")
    if execution.get("accepted") is not True or execution.get("prepare_result") != "pass":
        raise ValueError(f"generation execution is not accepted: {case_id}")
    stages = {
        stage.get("name"): stage
        for stage in execution.get("stages") or []
        if isinstance(stage, dict)
    }
    for stage, expected in EXPECTED_STAGE_RESULTS.items():
        evidence = stages.get(stage) or {}
        if evidence.get("passed") is not True or evidence.get("result") != expected:
            raise ValueError(f"generation execution mismatch for {case_id}: {stage}")

    prepared_head_path = artifact_dir / "prepared_head.txt"
    prepared_head_source = None
    if prepared_head_path.is_file():
        prepared_head = _prepared_head_candidate(
            prepared_head_path.read_text(encoding="utf-8"),
            str(prepared_head_path),
        )
        prepared_head_source = "artifact_file"
    else:
        prepared_head = None
    for value, label in (
        (execution.get("prepared_head"), "local_execution.json"),
        (result.get("prepared_head"), "result"),
        (row.get("prepared_head"), "row"),
    ):
        candidate = _prepared_head_candidate(value, label)
        if candidate is None:
            continue
        if prepared_head is not None and prepared_head != candidate:
            raise ValueError(f"generation prepared_head mismatch: {case_id}")
        if prepared_head is None:
            prepared_head_source = label
        prepared_head = candidate
    if prepared_head is None and require_prepared_head:
        raise ValueError(f"missing generation prepared_head: {case_id}")
    if prepared_head is not None and execution.get("prepared_head") is not None:
        if _prepared_head_candidate(execution.get("prepared_head"), "local_execution.json") != prepared_head:
            raise ValueError(f"generation prepared_head mismatch: {case_id}")
    if execution.get("image_name") != result.get("prepared_image"):
        raise ValueError(f"generation image mismatch: {case_id}")
    if execution.get("workdir") != result.get("workdir"):
        raise ValueError(f"generation workdir mismatch: {case_id}")
    return {
        "source": "generation",
        "prepared_head": prepared_head,
        "prepared_head_source": prepared_head_source,
        "prepared_image": result["prepared_image"],
        "workdir": result["workdir"],
        "execution": execution,
    }


def validate_case_source(row: dict[str, Any]) -> dict[str, Any]:
    reverify = row.get("reverify")
    if isinstance(reverify, dict):
        if reverify.get("accepted") is not True:
            raise ValueError(f"input row is not independently reverified: {row_case_id(row)}")
        metadata = reverify.get("metadata") or {}
        return {
            "source": "reverify",
            "prepared_head": _prepared_head_candidate(
                reverify.get("prepared_head") or row.get("prepared_head"),
                "reverify",
            ),
            "prepared_head_source": (
                "reverify_row"
                if reverify.get("prepared_head") or row.get("prepared_head")
                else None
            ),
            "prepared_image": reverify.get("rebuilt_image") or row.get("prepared_image"),
            "workdir": metadata.get("workdir") or reverify.get("workdir") or row.get("workdir"),
        }
    return validate_generation_success(row)


def case_output_dir(output_dir: Path, row: dict[str, Any]) -> Path:
    return output_dir / "cases" / row_case_id(row)


def compact_issue(issue: dict[str, Any], max_chars: int) -> dict[str, Any]:
    return {
        "number": issue.get("number"),
        "title": issue.get("title") or "",
        "body": compact_text(issue.get("body"), max_chars),
        "state": issue.get("state") or "",
        "labels": issue.get("labels") or [],
    }


def materialize_context(row: dict[str, Any], args: argparse.Namespace) -> Path:
    repo = row_repo(row)
    artifact_dir = row_artifact_dir(row)
    case_data = read_json(artifact_dir / "case.json")
    result_path = artifact_dir / "result.json"
    result = read_json(result_path) if result_path.is_file() else row.get("result") or {}
    validation = validate_case_source(row)
    source = case_data.get("source_metadata") or {}
    issues = [
        compact_issue(issue, args.max_source_chars)
        for issue in source.get("resolved_issues_data") or []
        if isinstance(issue, dict)
    ]
    repo_root = (args.project_root / "repo" / repo.replace("/", "__")).resolve()
    context = {
        "case_identity": {
            "case_id": row_case_id(row),
            "repo": repo,
            "number": row_number(row),
            "base_sha": row_base_sha(row),
            "language": source.get("seed_language") or source.get("language"),
        },
        "source_text": {
            "pr_title": source.get("title") or "",
            "pr_body": compact_text(source.get("body"), args.max_source_chars),
            "resolved_issues": issues,
        },
        "source_metadata": {
            "modified_files": source.get("modified_files") or [],
            "gold_file_count": source.get("gold_file_count"),
            "gold_lines_added": source.get("gold_lines_added"),
            "gold_lines_removed": source.get("gold_lines_removed"),
        },
        "verification": {
            "case_result": result,
            "validation_source": validation["source"],
            "generation_execution": validation.get("execution") or {},
            "independent_reverify": row.get("reverify") or {},
        },
        "source_fingerprint": {
            "source_run": row.get("source_run"),
            "source_kind": row.get("source_kind"),
            "validation_source": validation["source"],
            "prepared_head": validation.get("prepared_head"),
            "prepared_image": validation.get("prepared_image"),
            "workdir": validation.get("workdir"),
        },
        "artifact_paths": {
            "artifact_dir": str(artifact_dir),
            "case_json": str(artifact_dir / "case.json"),
            "result_json": str(result_path),
            "gold_patch": str(artifact_dir / "gold.patch"),
            "prepare_script": str(artifact_dir / "prepare_script.sh"),
            "target_test": str(artifact_dir / "test.sh"),
            "regression_test": str(artifact_dir / "regression.sh"),
            "repository": str(repo_root),
        },
    }
    case_dir = case_output_dir(args.output_dir, row)
    case_dir.mkdir(parents=True, exist_ok=True)
    context_path = case_dir / "context.json"
    write_json(context_path, context)
    return context_path


def source_fingerprint(row: dict[str, Any]) -> dict[str, Any]:
    validation = validate_case_source(row)
    return {
        "source_run": row.get("source_run"),
        "source_kind": row.get("source_kind"),
        "validation_source": validation["source"],
        "prepared_head": validation.get("prepared_head"),
        "prepared_image": validation.get("prepared_image"),
        "workdir": validation.get("workdir"),
    }


def context_matches_source(case_dir: Path, row: dict[str, Any]) -> bool:
    if not row.get("source_file") and not row.get("source_run"):
        return True
    context_path = case_dir / "context.json"
    if not context_path.is_file():
        return False
    context = read_json(context_path)
    return context.get("source_fingerprint") == source_fingerprint(row)


def prior_context_matches_source(case_dir: Path, row: dict[str, Any]) -> bool:
    try:
        return context_matches_source(case_dir, row)
    except (json.JSONDecodeError, TypeError, ValueError):
        return False


def check_identity(data: dict[str, Any], row: dict[str, Any]) -> None:
    expected = (row_case_id(row), row_repo(row), row_number(row))
    actual = (str(data.get("case_id") or ""), str(data.get("repo") or ""), int(data.get("number") or 0))
    if actual != expected:
        raise ValueError(f"identity mismatch: expected {expected}, got {actual}")


def validate_anchor(data: dict[str, Any]) -> None:
    if data.get("anchor_source") not in ANCHOR_SOURCES:
        raise ValueError("invalid anchor_source")
    issues = data.get("anchor_issue_numbers")
    if not isinstance(issues, list) or any(not isinstance(value, int) for value in issues):
        raise ValueError("anchor_issue_numbers must be a list of integers")


def validate_generated(path: Path, row: dict[str, Any]) -> dict[str, Any]:
    data = read_json(path)
    check_identity(data, row)
    validate_anchor(data)
    if not str(data.get("problem_statement") or "").strip():
        raise ValueError("empty problem_statement")
    return data


def validate_verified(path: Path, row: dict[str, Any]) -> dict[str, Any]:
    data = read_json(path)
    check_identity(data, row)
    validate_anchor(data)
    status = str(data.get("review_status") or "").lower()
    if status not in ACCEPTED_VERIFY_STATUSES | {"rejected"}:
        raise ValueError("invalid review_status")
    if status == "rejected":
        if not str(data.get("review_notes") or "").strip():
            raise ValueError("rejected output requires review_notes")
    elif not str(data.get("problem_statement") or "").strip():
        raise ValueError("empty verified problem_statement")
    return data


def hard_leakage_hits(problem_statement: str) -> list[str]:
    return [name for name, pattern in HARD_LEAK_PATTERNS.items() if pattern.search(problem_statement)]


def render_prompt(template_path: Path, case_dir: Path) -> str:
    return template_path.read_text(encoding="utf-8").replace("{CASE_DIR}", str(case_dir))


def run_codex(prompt: str, case_dir: Path, stage: str, args: argparse.Namespace) -> dict[str, Any]:
    prompt_path = case_dir / f"prompt_{stage}.md"
    log_path = case_dir / f"codex_{stage}.jsonl"
    stderr_path = case_dir / f"codex_{stage}.stderr.log"
    last_message_path = case_dir / f"last_message_{stage}.txt"
    prompt_path.write_text(prompt, encoding="utf-8")

    if args.dry_run:
        return {
            "codex_exit": 0,
            "duration_sec": 0.0,
            "prompt_path": str(prompt_path),
            "log_path": str(log_path),
            "stderr_path": str(stderr_path),
            "last_message_path": str(last_message_path),
        }

    cmd = [
        args.codex_bin,
        "exec",
        "--json",
        "--strict-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--sandbox",
        "workspace-write",
    ]
    if args.model:
        cmd.extend(["--model", args.model])
    cmd.extend(
        [
            "--cd",
            str(args.project_root),
            "--output-last-message",
            str(last_message_path),
            "-",
        ]
    )
    env = os.environ.copy()
    env["CODEX_HOME"] = str(args.codex_home)
    env.setdefault("NO_PROXY", "127.0.0.1,localhost,10.0.0.0/8,.svc,.cluster.local")
    env.setdefault("no_proxy", env["NO_PROXY"])

    started = time.time()
    with log_path.open("w", encoding="utf-8") as stdout, stderr_path.open(
        "w", encoding="utf-8"
    ) as stderr:
        proc = subprocess.run(
            cmd,
            input=prompt,
            text=True,
            cwd=args.project_root,
            env=env,
            stdout=stdout,
            stderr=stderr,
            timeout=args.timeout_sec,
        )
    return {
        "codex_exit": proc.returncode,
        "duration_sec": round(time.time() - started, 3),
        "prompt_path": str(prompt_path),
        "log_path": str(log_path),
        "stderr_path": str(stderr_path),
        "last_message_path": str(last_message_path),
    }


def run_gen_one(row: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    case_dir = case_output_dir(args.output_dir, row)
    output_path = case_dir / "problem_statement.json"
    context_path = case_dir / "context.json"
    source_matches = prior_context_matches_source(case_dir, row)
    materialize_context(row, args)
    if output_path.is_file() and not args.force:
        try:
            if source_matches:
                validate_generated(output_path, row)
                return {"case_id": row_case_id(row), "repo": row_repo(row), "number": row_number(row), "status": "skipped"}
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    output_path.unlink(missing_ok=True)
    prompt = render_prompt(args.gen_prompt, case_dir)
    run = run_codex(prompt, case_dir, "gen", args)
    if args.dry_run:
        status = "dry_run"
    else:
        validate_generated(output_path, row)
        status = "generated"
    return {
        "case_id": row_case_id(row),
        "repo": row_repo(row),
        "number": row_number(row),
        "status": status,
        "model": args.model,
        **run,
    }


def run_verify_one(row: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    case_dir = case_output_dir(args.output_dir, row)
    generated_path = case_dir / "problem_statement.json"
    output_path = case_dir / "problem_statement_verified.json"
    context_path = case_dir / "context.json"
    source_matches = prior_context_matches_source(case_dir, row)
    materialize_context(row, args)
    validate_generated(generated_path, row)
    if output_path.is_file() and not args.force:
        try:
            if source_matches:
                data = validate_verified(output_path, row)
                return {
                    "case_id": row_case_id(row),
                    "repo": row_repo(row),
                    "number": row_number(row),
                    "status": "skipped",
                    "review_status": data["review_status"],
                }
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    output_path.unlink(missing_ok=True)
    prompt = render_prompt(args.verify_prompt, case_dir)
    run = run_codex(prompt, case_dir, "verify", args)
    if args.dry_run:
        status = "dry_run"
        review_status = ""
    else:
        data = validate_verified(output_path, row)
        review_status = str(data["review_status"]).lower()
        status = "verified"
    return {
        "case_id": row_case_id(row),
        "repo": row_repo(row),
        "number": row_number(row),
        "status": status,
        "review_status": review_status,
        "model": args.model,
        **run,
    }


def write_progress(
    path: Path,
    stage: str,
    round_number: int,
    stats: Counter[str],
    total: int,
    started: float,
    args: argparse.Namespace,
) -> None:
    write_json(
        path,
        {
            "stage": stage,
            "round": round_number,
            "input": str(args.input),
            "output_dir": str(args.output_dir),
            "processed": stats["processed"],
            "total": total,
            "workers": args.workers,
            "worker_limit": current_worker_limit(args),
            "worker_limit_file": (
                str(args.worker_limit_file)
                if args.worker_limit_file is not None
                else None
            ),
            "model": args.model,
            "elapsed_sec": round(time.time() - started, 3),
            "counts": dict(stats),
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        },
    )


def current_worker_limit(args: argparse.Namespace) -> int:
    if args.worker_limit_file is None:
        return args.workers
    path = args.worker_limit_file
    if not path.is_file():
        raise FileNotFoundError(path)
    raw = path.read_text(encoding="utf-8").strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"invalid worker limit in {path}: {raw!r}") from exc
    if not 1 <= value <= args.workers:
        raise ValueError(
            f"worker limit must be between 1 and {args.workers}: {value}"
        )
    return value


def run_stage_round(
    stage: str,
    rows: list[dict[str, Any]],
    args: argparse.Namespace,
    runner: Any,
    round_number: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    started = time.time()
    stats: Counter[str] = Counter()
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    progress_path = args.output_dir / f"{stage}_progress.json"

    with concurrent.futures.ThreadPoolExecutor(
        max_workers=args.workers,
        thread_name_prefix=f"hwe-psgen-{stage}-r{round_number}",
    ) as pool:
        row_iter = iter(rows)
        futures: dict[concurrent.futures.Future, dict[str, Any]] = {}

        def fill_slots() -> None:
            target = current_worker_limit(args)
            while len(futures) < target:
                try:
                    row = next(row_iter)
                except StopIteration:
                    return
                futures[pool.submit(runner, row, args)] = row

        fill_slots()
        index = 0
        while futures:
            completed, _ = concurrent.futures.wait(
                futures,
                return_when=concurrent.futures.FIRST_COMPLETED,
            )
            for future in completed:
                row = futures.pop(future)
                index += 1
                try:
                    result = future.result()
                except subprocess.TimeoutExpired as exc:
                    result = {
                        "case_id": row_case_id(row),
                        "repo": row_repo(row),
                        "number": row_number(row),
                        "status": "error",
                        "error": f"TimeoutExpired after {exc.timeout}s",
                    }
                except Exception as exc:
                    result = {
                        "case_id": row_case_id(row),
                        "repo": row_repo(row),
                        "number": row_number(row),
                        "status": "error",
                        "error": f"{type(exc).__name__}:{exc}",
                    }
                results.append(result)
                status = str(result.get("status") or "unknown")
                stats[status] += 1
                stats["processed"] += 1
                if status == "error":
                    errors.append(result)
                if args.progress_every and (
                    index % args.progress_every == 0 or index == len(rows)
                ):
                    write_progress(
                        progress_path,
                        stage,
                        round_number,
                        stats,
                        len(rows),
                        started,
                        args,
                    )
                    print(
                        json.dumps(
                            {
                                "stage": stage,
                                "round": round_number,
                                "done": index,
                                "total": len(rows),
                                "worker_limit": current_worker_limit(args),
                                "counts": dict(stats),
                            },
                            ensure_ascii=False,
                        )
                    )
            fill_slots()

    write_jsonl(args.output_dir / f"{stage}_round{round_number}_results.jsonl", results)
    write_jsonl(args.output_dir / f"{stage}_round{round_number}_errors.jsonl", errors)
    summary = {
        "stage": stage,
        "round": round_number,
        "input": str(args.input),
        "total": len(rows),
        "workers": args.workers,
        "worker_limit": current_worker_limit(args),
        "worker_limit_file": (
            str(args.worker_limit_file)
            if args.worker_limit_file is not None
            else None
        ),
        "model": args.model,
        "counts": dict(stats),
        "errors": len(errors),
        "elapsed_sec": round(time.time() - started, 3),
    }
    write_json(args.output_dir / f"{stage}_round{round_number}_summary.json", summary)
    return summary, results


def run_stage_with_resume(
    stage: str,
    rows: list[dict[str, Any]],
    args: argparse.Namespace,
    runner: Any,
) -> dict[str, Any]:
    started = time.time()
    latest: dict[str, dict[str, Any]] = {}
    pending = rows
    round_summaries: list[dict[str, Any]] = []
    max_rounds = 1 if args.dry_run else args.max_rounds

    for round_number in range(1, max_rounds + 1):
        round_args = argparse.Namespace(**vars(args))
        if round_number > 1:
            round_args.force = False
        round_summary, round_results = run_stage_round(
            stage,
            pending,
            round_args,
            runner,
            round_number,
        )
        round_summaries.append(round_summary)
        for result in round_results:
            latest[str(result["case_id"])] = result
        failed = {
            str(result["case_id"])
            for result in round_results
            if result.get("status") == "error"
        }
        if not failed or args.dry_run:
            break
        pending = [row for row in rows if row_case_id(row) in failed]
        print(json.dumps({"stage": stage, "round": round_number, "retrying": len(pending)}, ensure_ascii=False))

    final_results = [latest[row_case_id(row)] for row in rows]
    final_errors = [result for result in final_results if result.get("status") == "error"]
    stats: Counter[str] = Counter(str(result.get("status") or "unknown") for result in final_results)
    stats["processed"] = len(final_results)
    write_jsonl(args.output_dir / f"{stage}_results.jsonl", final_results)
    write_jsonl(args.output_dir / f"{stage}_errors.jsonl", final_errors)
    summary = {
        "stage": stage,
        "input": str(args.input),
        "total": len(rows),
        "workers": args.workers,
        "worker_limit": current_worker_limit(args),
        "worker_limit_file": (
            str(args.worker_limit_file)
            if args.worker_limit_file is not None
            else None
        ),
        "model": args.model,
        "counts": dict(stats),
        "errors": len(final_errors),
        "elapsed_sec": round(time.time() - started, 3),
        "max_rounds": max_rounds,
        "rounds_run": len(round_summaries),
        "rounds": round_summaries,
    }
    write_json(args.output_dir / f"{stage}_summary.json", summary)
    return summary


def collect_verified(rows: list[dict[str, Any]], args: argparse.Namespace) -> dict[str, Any]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()
    for row in rows:
        case_id = row_case_id(row)
        path = case_output_dir(args.output_dir, row) / "problem_statement_verified.json"
        if not path.is_file():
            rejected.append({"case_id": case_id, "repo": row_repo(row), "number": row_number(row), "reason": "missing_verified_output"})
            status_counts["missing_verified_output"] += 1
            continue
        try:
            data = validate_verified(path, row)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            rejected.append({"case_id": case_id, "repo": row_repo(row), "number": row_number(row), "reason": "invalid_verified_output", "error": f"{type(exc).__name__}:{exc}"})
            status_counts["invalid_verified_output"] += 1
            continue
        review_status = str(data["review_status"]).lower()
        if review_status not in ACCEPTED_VERIFY_STATUSES:
            rejected.append({"case_id": case_id, "repo": row_repo(row), "number": row_number(row), "reason": "model_rejected", "review_notes": data.get("review_notes") or ""})
            status_counts["model_rejected"] += 1
            continue
        problem_statement = str(data["problem_statement"]).strip()
        leakage = hard_leakage_hits(problem_statement)
        if leakage:
            rejected.append({"case_id": case_id, "repo": row_repo(row), "number": row_number(row), "reason": "hard_leakage", "leakage": leakage})
            status_counts["hard_leakage"] += 1
            continue
        output = dict(row)
        output["problem_statement"] = problem_statement
        output["agent_visible_fields"] = ["problem_statement"]
        validation = validate_case_source(row)
        output["validation_source"] = validation["source"]
        for field in ("prepared_head", "prepared_image", "workdir"):
            value = validation.get(field)
            if value not in (None, ""):
                output[field] = value
        output["psgen"] = {
            "runner": "codex_exec",
            "model": args.model,
            "review_status": review_status,
            "anchor_source": data["anchor_source"],
            "anchor_issue_numbers": data["anchor_issue_numbers"],
        }
        if "psgen" in row and row.get("problem_statement") == problem_statement:
            output["psgen"] = dict(row["psgen"])
        accepted.append(output)
        status_counts[review_status] += 1

    write_jsonl(args.output_dir / "verified.jsonl", accepted)
    write_jsonl(args.output_dir / "verify_rejected.jsonl", rejected)
    verify_errors_path = args.output_dir / "verify_errors.jsonl"
    verify_complete = not (
        verify_errors_path.is_file() and read_jsonl(verify_errors_path)
    )
    final_path = (
        publish_final_registry(accepted, rows, args)
        if verify_complete
        else None
    )
    summary = {
        "input": str(args.input),
        "total": len(rows),
        "accepted": len(accepted),
        "rejected": len(rejected),
        "counts": dict(status_counts),
        "output": str(args.output_dir / "verified.jsonl"),
        "verify_complete": verify_complete,
        "final_registry": str(final_path) if final_path is not None else None,
    }
    write_json(args.output_dir / "collect_summary.json", summary)
    return summary


def publish_final_registry(
    accepted: list[dict[str, Any]], rows: list[dict[str, Any]], args: argparse.Namespace
) -> Path | None:
    final_root = getattr(args, "final_root", None)
    if final_root is None:
        return None
    repositories = {row_repo(row).lower() for row in accepted}
    if not repositories:
        repositories = {row_repo(row).lower() for row in rows}
    if len(repositories) != 1:
        raise ValueError("--final-root requires exactly one repository")
    repository = next(iter(repositories))
    target = args.output_dir / "verified.jsonl"
    destination_dir = final_repo_dir(final_root.resolve(), repository)
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / "accepted.jsonl"
    if destination.exists() or destination.is_symlink():
        if destination.is_symlink() and destination.resolve() == target.resolve():
            return destination
        raise FileExistsError(destination)
    destination.symlink_to(Path(os.path.relpath(target, destination_dir)))
    return destination


def select_rows(rows: list[dict[str, Any]], args: argparse.Namespace) -> list[dict[str, Any]]:
    repos = {repo.lower() for repo in args.repo}
    case_ids = set(args.only_case_id)
    selected = [
        row
        for row in rows
        if (not repos or row_repo(row).lower() in repos)
        and (not case_ids or row_case_id(row) in case_ids)
    ]
    if args.limit is not None:
        selected = selected[: args.limit]
    seen: set[str] = set()
    for row in selected:
        case_id = row_case_id(row)
        if case_id in seen:
            raise ValueError(f"duplicate case_id: {case_id}")
        seen.add(case_id)
        row_repo(row)
        row_number(row)
        row_base_sha(row)
        row_artifact_dir(row)
        validate_case_source(row)
    return selected


def resolve_project_path(project_root: Path, path: Path) -> Path:
    return path if path.is_absolute() else project_root / path


def main() -> int:
    args = parse_args()
    if args.workers < 1:
        raise ValueError("--workers must be positive")
    if args.workers > MAX_WORKERS:
        raise ValueError(f"--workers cannot exceed {MAX_WORKERS}")
    if args.timeout_sec < 1:
        raise ValueError("--timeout-sec must be positive")
    if args.max_rounds < 1:
        raise ValueError("--max-rounds must be positive")
    args.input = args.input.resolve()
    args.output_dir = args.output_dir.resolve()
    args.project_root = args.project_root.resolve()
    args.codex_home = args.codex_home.resolve()
    if args.worker_limit_file is not None:
        args.worker_limit_file = args.worker_limit_file.resolve()
        current_worker_limit(args)
    args.gen_prompt = resolve_project_path(args.project_root, args.gen_prompt)
    args.verify_prompt = resolve_project_path(args.project_root, args.verify_prompt)
    if not args.dry_run and not args.codex_home.is_dir():
        raise FileNotFoundError(args.codex_home)
    if not args.gen_prompt.is_file():
        raise FileNotFoundError(args.gen_prompt)
    if not args.verify_prompt.is_file():
        raise FileNotFoundError(args.verify_prompt)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    rows = select_rows(read_jsonl(args.input), args)
    write_jsonl(args.output_dir / "inputs.jsonl", rows)

    summaries: list[dict[str, Any]] = []
    if args.action in {"gen", "all"}:
        summaries.append(run_stage_with_resume("gen", rows, args, run_gen_one))
    if args.action in {"verify", "all"}:
        summary = run_stage_with_resume("verify", rows, args, run_verify_one)
        summaries.append(summary)
        if not args.dry_run:
            summaries.append(collect_verified(rows, args))

    print(json.dumps({"summaries": summaries}, ensure_ascii=False, sort_keys=True))
    return 1 if any(summary.get("errors", 0) for summary in summaries) else 0


if __name__ == "__main__":
    raise SystemExit(main())
