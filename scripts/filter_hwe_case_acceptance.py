#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any


REQUIRED_STRING_FIELDS = (
    "repo",
    "case_id",
    "base_sha",
    "profile",
    "prepared_image",
    "prepared_runtime",
    "workdir",
    "prepare_script",
    "test_script",
    "regression_script",
    "base_test_signature",
    "gold_test_signature",
)
EXPECTED_RESULTS = {
    "prepare_result": "pass",
    "base_test_result": "fail",
    "base_regression_result": "pass",
    "gold_test_result": "pass",
    "gold_regression_result": "pass",
}
SCRIPT_FILES = {
    "prepare_script": "prepare_script.sh",
    "test_script": "test.sh",
    "regression_script": "regression.sh",
}
ALLOWED_ARTIFACT_NAMES = {
    "attempts",
    "case.json",
    "gold.patch",
    "logs",
    "prepare_script.sh",
    "regression.sh",
    "result.json",
    "test.sh",
    "prepared_head.txt",
}
FORBIDDEN_TEST_PATTERNS = {
    "patch_operation": re.compile(
        r"(?im)^\s*(?:sudo\s+)?(?:git\s+(?:apply|reset|checkout)|patch)(?:\s|$)"
    ),
    "repository_inspection": re.compile(
        r"(?im)^\s*(?:sudo\s+)?git\s+(?:diff|status)(?:\s|$)"
    ),
    "patch_or_metadata_path": re.compile(
        r"(?i)(?:gold|test)\.patch|case\.json|result\.json"
    ),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply the HWE four-result mechanical acceptance contract.",
    )
    parser.add_argument(
        "--input",
        nargs="+",
        required=True,
        type=Path,
        help="results.jsonl files or directories containing results.jsonl",
    )
    parser.add_argument("--output-dir", required=True, type=Path)
    return parser.parse_args()


def result_path(path: Path) -> Path:
    return path / "results.jsonl" if path.is_dir() else path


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


def text(value: Any) -> str:
    return str(value or "").strip()


def script_header_valid(script: str) -> bool:
    lines = script.splitlines()
    return (
        len(lines) >= 2
        and lines[0] == "#!/usr/bin/env bash"
        and lines[1] == "set -euo pipefail"
    )


def reject_reasons(row: dict[str, Any]) -> list[str]:
    result = row.get("result")
    if not isinstance(result, dict):
        return ["missing_result"]

    reasons: list[str] = []
    if text(row.get("runner_status")).lower() != "success":
        reasons.append("runner_status_not_success")
    if text(row.get("case_status")).lower() != "success":
        reasons.append("case_status_not_success")
    if text(result.get("status")).lower() != "success":
        reasons.append("result_status_not_success")

    for field in REQUIRED_STRING_FIELDS:
        if not text(result.get(field)):
            reasons.append(f"missing_{field}")
    if not isinstance(result.get("number"), int):
        reasons.append("missing_number")
    if result.get("failure") is not None:
        reasons.append("success_has_failure")
    if not isinstance(result.get("notes"), list):
        reasons.append("notes_not_list")
    if text(result.get("prepared_runtime")) != "local_docker":
        reasons.append("prepared_runtime_not_local_docker")

    for field, expected in EXPECTED_RESULTS.items():
        if text(result.get(field)).lower() != expected:
            reasons.append(f"{field}_not_{expected}")

    if text(result.get("base_sha")).lower() != text(row.get("base_sha")).lower():
        reasons.append("base_sha_mismatch")
    if result.get("number") != row.get("number"):
        reasons.append("number_mismatch")
    if text(result.get("repo")) != text(row.get("repo")):
        reasons.append("repo_mismatch")
    if text(result.get("case_id")) != text(row.get("case_id")):
        reasons.append("case_id_mismatch")

    scripts = {
        field: str(result.get(field) or "")
        for field in SCRIPT_FILES
    }
    for field, script in scripts.items():
        if script and not script_header_valid(script):
            reasons.append(f"{field}_invalid_header")
    if scripts["test_script"].strip() == scripts["regression_script"].strip():
        reasons.append("test_and_regression_identical")

    for field in ("test_script", "regression_script"):
        script = scripts[field]
        for name, pattern in FORBIDDEN_TEST_PATTERNS.items():
            if pattern.search(script):
                reasons.append(f"{field}_{name}")

    logs = result.get("logs")
    if not isinstance(logs, dict):
        reasons.append("logs_not_object")
    else:
        for stage in (
            "prepare",
            "base_test",
            "base_regression",
            "gold_test",
            "gold_regression",
        ):
            path = text(logs.get(stage))
            if not path:
                reasons.append(f"missing_log_{stage}")
            elif not Path(path).is_file():
                reasons.append(f"log_missing_{stage}")

    artifact_value = row.get("artifact_dir")
    if not artifact_value:
        reasons.append("missing_artifact_dir")
        return reasons
    artifact_dir = Path(str(artifact_value))
    if not artifact_dir.is_dir():
        reasons.append("artifact_dir_missing")
        return reasons

    for field, filename in SCRIPT_FILES.items():
        path = artifact_dir / filename
        if not path.is_file():
            reasons.append(f"missing_artifact_{filename}")
        elif path.read_text(encoding="utf-8").strip() != scripts[field].strip():
            reasons.append(f"artifact_mismatch_{filename}")

    if not (artifact_dir / "gold.patch").is_file():
        reasons.append("missing_artifact_gold_patch")

    execution_path = artifact_dir / "logs" / "local_execution.json"
    if not execution_path.is_file():
        reasons.append("missing_local_execution")
    else:
        execution = json.loads(execution_path.read_text(encoding="utf-8"))
        if execution.get("accepted") is not True:
            reasons.append("local_execution_not_accepted")
        if text(execution.get("prepared_runtime")) != "local_docker":
            reasons.append("local_execution_runtime_mismatch")
        if text(execution.get("image_name")) != text(result.get("prepared_image")):
            reasons.append("local_execution_image_mismatch")
        if text(execution.get("profile")) != text(result.get("profile")):
            reasons.append("local_execution_profile_mismatch")
        if text(execution.get("base_commit")).lower() != text(result.get("base_sha")).lower():
            reasons.append("local_execution_base_sha_mismatch")
        if text(execution.get("workdir")) != text(result.get("workdir")):
            reasons.append("local_execution_workdir_mismatch")
        if text(execution.get("prepare_result")) != "pass":
            reasons.append("local_execution_prepare_not_pass")
        if execution.get("failure") is not None:
            reasons.append("local_execution_has_failure")
        metadata = execution.get("metadata") or {}
        if text(metadata.get("repo")) != text(result.get("repo")):
            reasons.append("local_execution_repo_mismatch")
        stages = {
            stage.get("name"): stage
            for stage in execution.get("stages") or []
            if isinstance(stage, dict)
        }
        for stage_name, expected in (
            ("base_test", "fail"),
            ("base_regression", "pass"),
            ("gold_test", "pass"),
            ("gold_regression", "pass"),
        ):
            stage = stages.get(stage_name)
            if not stage or stage.get("passed") is not True:
                reasons.append(f"local_execution_{stage_name}_not_passed")
            elif text(stage.get("result")) != expected:
                reasons.append(f"local_execution_{stage_name}_result_mismatch")
        for stage_name, field in (
            ("base_test", "base_test_signature"),
            ("gold_test", "gold_test_signature"),
        ):
            if text(stages.get(stage_name, {}).get("signature")) != text(result.get(field)):
                reasons.append(f"local_execution_{stage_name}_signature_mismatch")
        if isinstance(logs, dict) and execution.get("logs") != logs:
            reasons.append("local_execution_logs_mismatch")

    unexpected = sorted(
        path.name
        for path in artifact_dir.iterdir()
        if path.name not in ALLOWED_ARTIFACT_NAMES
    )
    if unexpected:
        reasons.append("unexpected_artifacts:" + ",".join(unexpected))

    return reasons


def main() -> int:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    kept = []
    rejected = []
    stats: Counter[str] = Counter()
    inputs = []
    for raw_path in args.input:
        path = result_path(raw_path)
        inputs.append(str(path))
        for row in read_jsonl(path):
            stats["total"] += 1
            reasons = reject_reasons(row)
            if reasons:
                rejected_row = dict(row)
                rejected_row["mechanical_reject_reasons"] = reasons
                rejected.append(rejected_row)
                stats["rejected"] += 1
                for reason in reasons:
                    stats[f"reject_{reason}"] += 1
            else:
                kept.append(row)
                stats["kept"] += 1

    kept_path = args.output_dir / "mechanical_kept.jsonl"
    rejected_path = args.output_dir / "mechanical_rejected.jsonl"
    summary_path = args.output_dir / "mechanical_summary.json"
    write_jsonl(kept_path, kept)
    write_jsonl(rejected_path, rejected)
    summary = {
        "inputs": inputs,
        "outputs": {
            "kept": str(kept_path),
            "rejected": str(rejected_path),
            "summary": str(summary_path),
        },
        "required_matrix": EXPECTED_RESULTS,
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
