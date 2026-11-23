#!/usr/bin/env python3
"""Collect all eligible Case-generation sources for one HWE repository.

The source run directories remain immutable.  This command creates only the
repository-level PSGen input and its provenance/backfill records, so a later
resume can add another source without copying Case artifacts.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import subprocess
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from hwe_psgen_inputs import (
    is_prepared_head,
    load_seed_heads,
    read_image_head,
)
from hwe_run_paths import psgen_dir, repo_slug
from run_hwe_psgen_codex import (
    row_base_sha,
    row_case_id,
    row_number,
    row_repo,
    validate_case_source,
    validate_generation_success,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect and deduplicate all eligible PSGen inputs for one repository."
    )
    parser.add_argument("--repo", required=True, help="Repository in owner/name form.")
    parser.add_argument("--exclude-case-id", action="append", default=[])
    parser.add_argument(
        "--source",
        action="append",
        required=True,
        type=Path,
        help="A source JSONL. Repeat for Stage B, GPT top-ups, GLM runs and recoveries.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Repository PSGen directory. Defaults to <project>/profile_runs/psgen-<repo>.",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )
    parser.add_argument("--task-baseline-root", type=Path)
    parser.add_argument("--docker-bin", default="docker")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout-sec", type=int, default=600)
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f"expected an object at {path}:{line_number}")
            rows.append(value)
    return rows


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    temporary.replace(path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_kind(row: dict[str, Any]) -> str:
    if isinstance(row.get("reverify"), dict):
        return "reverify"
    return "generation"


def source_runtime(row: dict[str, Any], kind: str) -> dict[str, Any]:
    if kind == "generation":
        return validate_generation_success(row, require_prepared_head=False)
    return validate_case_source(row)


def existing_head(row: dict[str, Any], runtime: dict[str, Any]) -> tuple[str | None, str | None]:
    value = runtime.get("prepared_head") or row.get("prepared_head")
    if value is not None and str(value).strip():
        head = str(value).strip()
        if not is_prepared_head(head):
            raise ValueError(f"invalid prepared_head for {row_case_id(row)}")
        return head.lower(), runtime.get("prepared_head_source") or "existing_row"

    artifact_dir = row.get("artifact_dir")
    if isinstance(artifact_dir, str) and artifact_dir:
        path = Path(artifact_dir) / "prepared_head.txt"
        if path.is_file():
            head = path.read_text(encoding="utf-8").strip()
            if not is_prepared_head(head):
                raise ValueError(f"invalid prepared_head file: {path}")
            return head.lower(), "artifact_file"
    return None, None


def runtime_image_workdir(row: dict[str, Any], runtime: dict[str, Any]) -> tuple[str, str]:
    image = runtime.get("prepared_image")
    workdir = runtime.get("workdir")
    if not image or not workdir:
        result = row.get("result") or {}
        image = image or result.get("prepared_image")
        workdir = workdir or result.get("workdir")
    if not image or not workdir:
        reverify = row.get("reverify") or {}
        metadata = reverify.get("metadata") or {}
        image = image or reverify.get("rebuilt_image")
        workdir = workdir or metadata.get("workdir") or reverify.get("workdir")
    if not image or not workdir:
        raise ValueError(f"missing prepared image/workdir for {row_case_id(row)}")
    return str(image), str(workdir)


def source_run_name(source_file: Path) -> str:
    if source_file.parent.name in {"generation", "reverify", "review"}:
        return source_file.parent.parent.name
    return source_file.parent.name


def prepare_candidate(
    row: dict[str, Any],
    *,
    source_file: Path,
    source_rank: int,
    seed_heads: dict[str, str],
) -> dict[str, Any]:
    kind = source_kind(row)
    runtime = source_runtime(row, kind)
    repository = row_repo(row).lower()
    case_id = row_case_id(row)
    image, workdir = runtime_image_workdir(row, runtime)
    head, head_source = existing_head(row, runtime)
    if head is None and case_id in seed_heads:
        head = seed_heads[case_id]
        head_source = "task_baseline"
    return {
        "row": row,
        "kind": kind,
        "repo": repository,
        "case_id": case_id,
        "number": row_number(row),
        "base_sha": row_base_sha(row),
        "image": image,
        "workdir": workdir,
        "prepared_head": head,
        "prepared_head_source": head_source,
        "source_file": str(source_file.resolve()),
        "source_run": row.get("source_run") or source_run_name(source_file),
        "source_rank": source_rank,
    }


def read_missing_head(candidate: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    head = candidate["prepared_head"]
    if head is not None:
        return {
            "case_id": candidate["case_id"],
            "prepared_head": head,
            "source": candidate["prepared_head_source"],
            "image": candidate["image"],
            "workdir": candidate["workdir"],
            "source_run": candidate["source_run"],
            "source_file": candidate["source_file"],
        }
    head = read_image_head(
        candidate["image"],
        candidate["workdir"],
        docker_bin=args.docker_bin,
        timeout_sec=args.timeout_sec,
    )
    return {
        "case_id": candidate["case_id"],
        "prepared_head": head,
        "source": "prepared_image",
        "image": candidate["image"],
        "workdir": candidate["workdir"],
        "source_run": candidate["source_run"],
        "source_file": candidate["source_file"],
    }


def journal_key(record: dict[str, Any]) -> tuple[str, str, str]:
    image = record.get("image") or record.get("rebuilt_image")
    return (
        str(record["case_id"]),
        str(image or ""),
        str(record.get("workdir") or ""),
    )


def load_journal(path: Path) -> dict[tuple[str, str, str], dict[str, Any]]:
    if not path.is_file():
        return {}
    rows = read_jsonl(path)
    journal: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        if not is_prepared_head(row.get("prepared_head")):
            raise ValueError(f"invalid prepared head in journal for {row.get('case_id')}")
        row["prepared_head"] = str(row["prepared_head"]).lower()
        key = journal_key(row)
        previous = journal.get(key)
        if previous is not None and previous["prepared_head"] != row["prepared_head"]:
            raise ValueError(f"conflicting prepared heads in journal for {key[0]}")
        journal[key] = row
    return journal


def append_journal(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def select_candidates(
    repo: str,
    sources: list[Path],
    seed_heads: dict[str, str],
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]], Counter[str]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    excluded: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    for source_rank, source in enumerate(sources):
        source = source.resolve()
        if not source.is_file():
            raise FileNotFoundError(source)
        if source.suffix != ".jsonl":
            raise ValueError(f"source must be a JSONL file: {source}")
        rows = read_jsonl(source)
        counts[f"rows:{source}"] += len(rows)
        for line_number, row in enumerate(rows, start=1):
            try:
                if row_repo(row).lower() != repo:
                    raise ValueError("repository does not match --repo")
                candidate = prepare_candidate(
                    row,
                    source_file=source,
                    source_rank=source_rank,
                    seed_heads=seed_heads,
                )
            except (json.JSONDecodeError, FileNotFoundError, KeyError, TypeError, ValueError) as exc:
                excluded.append(
                    {
                        "source_file": str(source),
                        "line": line_number,
                        "case_id": row.get("case_id") or (row.get("result") or {}).get("case_id"),
                        "reason": f"{type(exc).__name__}:{exc}",
                    }
                )
                counts["excluded"] += 1
                continue
            grouped[candidate["case_id"]].append(candidate)
            counts[f"valid:{candidate['kind']}"] += 1
    return grouped, excluded, counts


def choose_candidate(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    identities = {
        (candidate["repo"], candidate["number"], candidate["base_sha"])
        for candidate in candidates
    }
    if len(identities) != 1:
        raise ValueError(f"conflicting identity for {candidates[0]['case_id']}")
    # Independently reverified evidence wins over generation-only evidence;
    # within one kind, the later --source argument wins.
    return max(
        candidates,
        key=lambda candidate: (
            candidate["kind"] == "reverify",
            candidate["source_rank"],
        ),
    )


def normalize_row(
    candidate: dict[str, Any],
    head_record: dict[str, Any],
    all_sources: list[dict[str, Any]],
) -> dict[str, Any]:
    output = dict(candidate["row"])
    output.update(
        {
            "source_run": candidate["source_run"],
            "source_file": candidate["source_file"],
            "source_kind": candidate["kind"],
            "source_rank": candidate["source_rank"],
            "source_runs": candidate["row"].get("source_runs") or all_sources,
            "prepared_head": head_record["prepared_head"],
            "prepared_head_source": head_record["source"],
            "prepared_image": candidate["image"],
            "workdir": candidate["workdir"],
            "validation_source": candidate["kind"],
        }
    )
    return output


def main() -> int:
    args = parse_args()
    if args.workers < 1:
        raise ValueError("--workers must be positive")
    if args.timeout_sec < 1:
        raise ValueError("--timeout-sec must be positive")
    repository = args.repo.strip().lower()
    repo = repo_slug(repository)
    project_root = args.project_root.resolve()
    output_dir = (
        args.output_dir.resolve()
        if args.output_dir is not None
        else psgen_dir(project_root / "profile_runs", args.repo).resolve()
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    sources = [path.resolve() for path in args.source]
    seed_heads = load_seed_heads(
        args.task_baseline_root.resolve()
        if args.task_baseline_root is not None
        else None
    )
    grouped, excluded, source_counts = select_candidates(
        repository, sources, seed_heads
    )
    for case_id in args.exclude_case_id:
        if case_id in grouped:
            del grouped[case_id]
            excluded.append({"case_id": case_id, "reason": "user_excluded"})

    chosen: dict[str, dict[str, Any]] = {}
    conflicts: list[dict[str, Any]] = []
    for case_id, candidates in grouped.items():
        try:
            chosen[case_id] = choose_candidate(candidates)
        except ValueError as exc:
            conflicts.append({"case_id": case_id, "reason": str(exc)})
    if conflicts:
        write_jsonl(output_dir / "conflicts.jsonl", conflicts)
        raise ValueError(f"found {len(conflicts)} conflicting case identities")
    if not chosen:
        write_jsonl(output_dir / "input.jsonl", [])
        write_jsonl(output_dir / "excluded.jsonl", excluded)
        write_jsonl(output_dir / "errors.jsonl", [])
        write_json(
            output_dir / "summary.json",
            {
                "complete": False,
                "repo": repository,
                "sources": [str(path) for path in sources],
                "source_counts": dict(source_counts),
                "excluded": len(excluded),
                "unique_case_ids": 0,
                "errors": 0,
                "reason": "no eligible case rows",
            },
        )
        return 1

    journal_path = output_dir / "prepared_heads.jsonl"
    journal = load_journal(journal_path)
    selected_records: dict[str, dict[str, Any]] = {}
    pending: list[dict[str, Any]] = []
    for case_id, candidate in chosen.items():
        record = journal.get(
            (case_id, candidate["image"], candidate["workdir"])
        )
        if record is not None:
            if not is_prepared_head(record.get("prepared_head")):
                raise ValueError(f"invalid prepared-head journal entry for {case_id}")
            if candidate["prepared_head"] is not None and (
                candidate["prepared_head"] != record["prepared_head"]
            ):
                raise ValueError(f"prepared-head changed for {case_id}")
            selected_records[case_id] = record
        else:
            pending.append(candidate)

    errors: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(read_missing_head, candidate, args): candidate
            for candidate in pending
        }
        for future in concurrent.futures.as_completed(futures):
            candidate = futures[future]
            try:
                record = future.result()
            except (FileNotFoundError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError) as exc:
                errors.append(
                    {
                        "case_id": candidate["case_id"],
                        "source_file": candidate["source_file"],
                        "error": f"{type(exc).__name__}:{exc}",
                    }
                )
                continue
            record["source_file"] = candidate["source_file"]
            selected_records[candidate["case_id"]] = record
            append_journal(journal_path, record)

    if errors:
        write_jsonl(output_dir / "errors.jsonl", errors)
        write_json(
            output_dir / "summary.json",
            {
                "complete": False,
                "repo": args.repo.lower(),
                "sources": [str(path) for path in sources],
                "source_counts": dict(source_counts),
                "unique_case_ids": len(chosen),
                "prepared_heads": len(selected_records),
                "errors": len(errors),
            },
        )
        return 1

    # Keep the journal complete even when the head was already present in the
    # source artifact; this makes a resumed intake self-describing.
    journal_records = load_journal(journal_path)
    for case_id, record in selected_records.items():
        if journal_key(record) not in journal_records:
            append_journal(journal_path, record)

    rows: list[dict[str, Any]] = []
    selected_by_kind: Counter[str] = Counter()
    for case_id, candidate in chosen.items():
        all_sources = [
            {
                "source_file": item["source_file"],
                "source_run": item["source_run"],
                "source_kind": item["kind"],
                "source_rank": item["source_rank"],
            }
            for item in sorted(
                grouped[case_id],
                key=lambda item: (item["source_rank"], item["source_file"]),
            )
        ]
        rows.append(normalize_row(candidate, selected_records[case_id], all_sources))
        selected_by_kind[candidate["kind"]] += 1
    rows.sort(key=lambda row: (int(row["number"]), str(row["case_id"])))
    write_jsonl(output_dir / "input.jsonl", rows)
    write_jsonl(output_dir / "excluded.jsonl", excluded)
    write_jsonl(output_dir / "errors.jsonl", [])
    summary = {
        "complete": True,
        "format_version": 1,
        "repo": args.repo.lower(),
        "repo_slug": repo,
        "sources": [
            {"path": str(path), "sha256": sha256_file(path)} for path in sources
        ],
        "source_counts": dict(source_counts),
        "excluded": len(excluded),
        "unique_case_ids": len(rows),
        "selected_by_source_kind": dict(selected_by_kind),
        "prepared_head_sources": dict(
            Counter(record["source"] for record in selected_records.values())
        ),
        "outputs": {
            "input": str(output_dir / "input.jsonl"),
            "prepared_heads": str(journal_path),
            "excluded": str(output_dir / "excluded.jsonl"),
            "errors": str(output_dir / "errors.jsonl"),
        },
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    write_json(output_dir / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
