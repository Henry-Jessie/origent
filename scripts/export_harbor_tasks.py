#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import shlex
from pathlib import Path

from hwe_run_paths import repo_slug


DEFAULT_ACCEPTED_ROOT = Path(__file__).resolve().parents[1] / "profile_runs" / "final"
EXPECTED_STAGE_RESULTS = {
    "base_test": "fail",
    "base_regression": "pass",
    "gold_test": "pass",
    "gold_regression": "pass",
}


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def generation_runtime(row: dict) -> dict:
    case_id = row["case_id"]
    if row.get("case_status") != "success" or row.get("runner_status") != "success":
        raise ValueError(f"case is not a generation success: {case_id}")
    result = row.get("result")
    if not isinstance(result, dict) or result.get("status") != "success":
        raise ValueError(f"missing successful generation result: {case_id}")
    if result.get("prepare_result") != "pass" or result.get("failure") is not None:
        raise ValueError(f"generation preparation failed: {case_id}")
    for stage, expected in EXPECTED_STAGE_RESULTS.items():
        if result.get(f"{stage}_result") != expected:
            raise ValueError(f"generation stage mismatch for {case_id}: {stage}")

    prepared_head = str(row.get("prepared_head") or "").strip()
    artifact_dir = Path(str(row.get("artifact_dir") or ""))
    execution_path = artifact_dir / "logs" / "local_execution.json"
    if not prepared_head:
        prepared_head = (artifact_dir / "prepared_head.txt").read_text(
            encoding="utf-8"
        ).strip()
    if len(prepared_head) != 40 or any(char not in "0123456789abcdefABCDEF" for char in prepared_head):
        raise ValueError(f"missing generation prepared_head: {case_id}")
    if execution_path.is_file():
        execution = json.loads(execution_path.read_text(encoding="utf-8"))
        if execution.get("accepted") is not True:
            raise ValueError(f"generation execution is not accepted: {case_id}")
        if execution.get("prepared_head") != prepared_head:
            raise ValueError(f"generation prepared_head mismatch: {case_id}")
        if execution.get("image_name") != result.get("prepared_image"):
            raise ValueError(f"generation image mismatch: {case_id}")
        if execution.get("workdir") != result.get("workdir"):
            raise ValueError(f"generation workdir mismatch: {case_id}")
    image = row.get("prepared_image") or result.get("prepared_image")
    workdir = row.get("workdir") or result.get("workdir")
    if not image or not workdir:
        raise ValueError(f"missing generation image/workdir: {case_id}")
    return {
        "validation_source": "generation",
        "image": image,
        "workdir": workdir,
        "prepared_head": prepared_head.lower(),
    }


def case_runtime(row: dict) -> dict:
    reverify = row.get("reverify")
    if not isinstance(reverify, dict):
        return generation_runtime(row)
    if reverify.get("accepted") is not True:
        raise ValueError(f"case is not independently reverified: {row['case_id']}")
    prepared_head = str(
        row.get("prepared_head") or reverify.get("prepared_head") or ""
    ).strip()
    if len(prepared_head) != 40 or any(char not in "0123456789abcdefABCDEF" for char in prepared_head):
        raise ValueError(f"missing reverify prepared_head: {row['case_id']}")
    image = row.get("prepared_image") or reverify.get("rebuilt_image")
    metadata = reverify.get("metadata") or {}
    workdir = row.get("workdir") or metadata.get("workdir") or reverify.get("workdir")
    if not image or not workdir:
        raise ValueError(f"missing reverify image/workdir: {row['case_id']}")
    return {
        "validation_source": "reverify",
        "image": image,
        "workdir": workdir,
        "prepared_head": prepared_head.lower(),
    }


def default_case_source(accepted_root: Path, repository: str) -> Path:
    repository_dir = accepted_root / repo_slug(repository)
    accepted = repository_dir / "accepted.jsonl"
    if accepted.is_file():
        return accepted
    return repository_dir / "reverify_kept.jsonl"


def select_evenly(rows: list[dict], limit: int) -> list[dict]:
    if limit > len(rows):
        raise ValueError(f"requested {limit} tasks from {len(rows)} available rows")
    if limit == 1:
        return [rows[len(rows) // 2]]
    return [rows[round(i * (len(rows) - 1) / (limit - 1))] for i in range(limit)]


def verifier_script(workdir: str) -> str:
    return f'''#!/usr/bin/env bash
set -uo pipefail

mkdir -p /logs/verifier
reward=0
workdir={shlex.quote(workdir)}
baseline=$(cat /tests/baseline_head.txt)

cd "$workdir" || {{
  echo "missing workdir: $workdir" > /logs/verifier/target.log
  echo "$reward" > /logs/verifier/reward.txt
  exit 0
}}

git status --porcelain > /logs/verifier/git-status.txt
git add -N -- . >/dev/null 2>&1 || true
git diff --binary "$baseline" -- . > /logs/verifier/model.patch

if [[ ! -s /logs/verifier/model.patch ]]; then
  echo "empty model patch" > /logs/verifier/target.log
  echo "$reward" > /logs/verifier/reward.txt
  exit 0
fi

if timeout --signal=TERM --kill-after=30s 1200s \
  bash /tests/target.sh > /logs/verifier/target.log 2>&1; then
  if timeout --signal=TERM --kill-after=30s 1200s \
    bash /tests/regression.sh > /logs/verifier/regression.log 2>&1; then
    reward=1
  fi
fi

echo "$reward" > /logs/verifier/reward.txt
exit 0
'''


def task_toml(
    case_id: str,
    image: str,
    repo: str,
    *,
    agent_network_mode: str = "no-network",
    environment_network_mode: str = "no-network",
    allowed_hosts: list[str] | None = None,
) -> str:
    repo_name = repo.split("/", 1)[1]
    hosts_line = (
        f"allowed_hosts = {json.dumps(allowed_hosts)}\n"
        if allowed_hosts
        else ""
    )
    return f'''version = "1.3"

[task]
name = "hwe-sft/{case_id}"
description = {json.dumps(f"Repair a verified behavior in {repo}.")}
authors = []
keywords = ["hwe-bench", {json.dumps(repo_name.lower())}]

[metadata]
difficulty = "medium"
category = "hardware-software"
tags = ["hwe-bench", "sft-trajectory", {json.dumps(repo_slug(repo))}]

[agent]
timeout_sec = 21600.0
network_mode = {json.dumps(agent_network_mode)}
{hosts_line}
[verifier]
timeout_sec = 3600.0

[environment]
network_mode = {json.dumps(environment_network_mode)}
docker_image = "{image}"
build_timeout_sec = 600.0
cpus = 8
memory_mb = 32768
storage_mb = 20480
gpus = 0
mcp_servers = []

[verifier.env]

[environment.env]

[solution.env]
'''


def materialize_task(
    workspace: Path,
    repository: str,
    row: dict,
    *,
    agent_network_mode: str = "no-network",
    environment_network_mode: str = "no-network",
    allowed_hosts: list[str] | None = None,
    flat: bool = False,
) -> dict:
    case_id = row["case_id"]
    task_dir = (
        workspace / "tasks" / case_id
        if flat
        else workspace / "tasks" / repo_slug(repository) / case_id
    )
    if task_dir.exists():
        raise FileExistsError(task_dir)

    result = row["result"]
    runtime = row["_runtime"]
    image = runtime["image"]
    workdir = runtime["workdir"]
    baseline = runtime["prepared_head"]
    tests = task_dir / "tests"
    tests.mkdir(parents=True)
    (task_dir / "task.toml").write_text(
        task_toml(
            case_id,
            image,
            repository,
            agent_network_mode=agent_network_mode,
            environment_network_mode=environment_network_mode,
            allowed_hosts=allowed_hosts,
        )
    )
    (tests / "baseline_head.txt").write_text(baseline + "\n")
    (tests / "target.sh").write_text(result["test_script"])
    (tests / "regression.sh").write_text(result["regression_script"])
    (tests / "test.sh").write_text(verifier_script(workdir))
    for path in tests.glob("*.sh"):
        path.chmod(0o755)
    (task_dir / "instruction.md").write_text(row["problem_statement"].rstrip() + "\n")

    return {
        "case_id": case_id,
        "number": row["number"],
        "base_sha": row["base_sha"],
        "prepared_image": image,
        "prepared_head": baseline,
        "validation_source": runtime["validation_source"],
        "task_path": str(task_dir),
    }


def build_config(
    template: Path,
    workspace: Path,
    job_name: str,
    repository: str,
    tasks: list[dict],
    concurrency: int,
    *,
    api_base_url: str,
    provider_name: str,
    model_id: str,
) -> dict:
    config = json.loads(template.read_text())
    config["job_name"] = job_name
    config["jobs_dir"] = str(workspace / "runs" / repo_slug(repository))
    config["n_attempts"] = 1
    config["n_concurrent_trials"] = concurrency
    config["retry"] = {"max_retries": 0}
    config["tasks"] = [{"path": task["task_path"]} for task in tasks]

    agent = config["agents"][0]
    agent["env"]["OPENAI_API_KEY"] = "${OPENAI_API_KEY}"
    agent["env"]["OPENAI_BASE_URL"] = api_base_url
    agent["env"]["OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX"] = "64000"
    agent["env"].update(
        {
            "HTTP_PROXY": "",
            "HTTPS_PROXY": "",
            "ALL_PROXY": "",
            "http_proxy": "",
            "https_proxy": "",
            "all_proxy": "",
        }
    )
    agent["model_name"] = f"{provider_name}/{model_id}"
    agent["kwargs"]["variant"] = "high"
    opencode = agent["kwargs"]["opencode_config"]
    providers = opencode.setdefault("provider", {})
    models = providers.setdefault(provider_name, {}).setdefault("models", {})
    model = models.setdefault(model_id, {"options": {}})
    model["reasoning"] = True
    model["limit"] = {"context": 262144, "input": 262144, "output": 65536}
    model.setdefault("options", {})["max_tokens"] = 65536
    opencode["compaction"] = {"auto": True, "prune": False, "reserved": 73728}
    return config


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Materialize verified HWE cases + PSGen statements into Harbor task directories."
    )
    parser.add_argument("--workspace", type=Path, default=Path("./harbor_workspace"))
    parser.add_argument("--accepted-root", type=Path, default=DEFAULT_ACCEPTED_ROOT)
    parser.add_argument(
        "--case-source",
        type=Path,
        help="Generation-success/PSGen JSONL or reverify-kept JSONL. Defaults to the repository file under --accepted-root.",
    )
    parser.add_argument("--repo", required=True)
    parser.add_argument("--psgen", type=Path, required=True)
    parser.add_argument(
        "--template",
        type=Path,
        default=None,
        help="Optional Harbor job JSON template. If omitted, only task directories and selection manifest are written.",
    )
    parser.add_argument("--job-name", default="origent-export")
    parser.add_argument("--case-id", action="append", default=[])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument(
        "--agent-network-mode",
        default=None,
        help="Harbor [agent] network_mode (defaults to 'allowlist' when --allowed-host is given, else 'no-network').",
    )
    parser.add_argument(
        "--environment-network-mode",
        default="no-network",
        help="Harbor [environment] network_mode (default: 'no-network'; match --agent-network-mode for crun).",
    )
    parser.add_argument(
        "--flat",
        action="store_true",
        help="Write tasks directly under <workspace>/tasks/<instance_id> for flat HARBOR_TASKS_DIR lookup.",
    )
    parser.add_argument("--allowed-host", action="append", default=[])
    parser.add_argument("--api-base-url", default="https://api.example.com/v1")
    parser.add_argument("--provider-name", default="openai")
    parser.add_argument("--model-id", default="origent")
    args = parser.parse_args()

    repository = args.repo.lower()
    case_source_path = args.case_source or default_case_source(
        args.accepted_root, repository
    )
    case_rows = read_jsonl(case_source_path)
    cases = {row["case_id"]: row for row in case_rows}
    if len(cases) != len(case_rows):
        raise ValueError(f"duplicate case_id in {case_source_path}")
    task_root = args.workspace / "tasks" if args.flat else args.workspace / "tasks" / repo_slug(repository)
    task_root.mkdir(parents=True, exist_ok=True)
    existing = {path.name for path in task_root.iterdir() if path.is_dir()}
    requested = set(args.case_id)
    candidates = []
    psgen_rows = read_jsonl(args.psgen)
    if {row["repo"].lower() for row in case_rows + psgen_rows} != {repository}:
        raise ValueError(f"input repositories do not match {args.repo}")
    for row in psgen_rows:
        cid = row["case_id"]
        if (
            cid not in cases
            or cid in existing
            or (requested and cid not in requested)
        ):
            continue
        source = cases[cid]
        if any(source[key] != row[key] for key in ("repo", "number", "base_sha")):
            raise ValueError(f"case identity mismatch: {cid}")
        candidate = dict(row)
        candidate["result"] = source["result"]
        candidate["_runtime"] = case_runtime(source)
        candidates.append(candidate)
    candidates.sort(key=lambda row: (row["number"], row["case_id"]))
    if requested:
        missing = requested - {row["case_id"] for row in candidates}
        if missing:
            raise ValueError(f"unavailable requested cases: {', '.join(sorted(missing))}")
        selected = candidates
    else:
        selected = candidates if args.limit is None else select_evenly(candidates, args.limit)
    if not selected:
        raise ValueError("no tasks selected")
    agent_network_mode = args.agent_network_mode or (
        "allowlist" if args.allowed_host else args.environment_network_mode
    )
    tasks = []
    for index, row in enumerate(selected, start=1):
        tasks.append(
            materialize_task(
                args.workspace,
                repository,
                row,
                agent_network_mode=agent_network_mode,
                environment_network_mode=args.environment_network_mode,
                allowed_hosts=args.allowed_host or None,
                flat=args.flat,
            )
        )
        if index % 10 == 0 or index == len(selected):
            print(json.dumps({"materialized": index, "total": len(selected)}), flush=True)

    concurrency = args.concurrency
    if concurrency < 1:
        raise ValueError("concurrency must be positive")

    config_dir = args.workspace / "configs" / repo_slug(repository)
    config_dir.mkdir(parents=True, exist_ok=True)
    selection_path = config_dir / f"{args.job_name}.selection.json"
    if selection_path.exists():
        raise FileExistsError(selection_path)

    config_path: Path | None = None
    if args.template is not None:
        config_path = config_dir / f"{args.job_name}.json"
        if config_path.exists():
            raise FileExistsError(config_path)
        config_path.write_text(
            json.dumps(
                build_config(
                    args.template,
                    args.workspace,
                    args.job_name,
                    repository,
                    tasks,
                    concurrency,
                    api_base_url=args.api_base_url,
                    provider_name=args.provider_name,
                    model_id=args.model_id,
                ),
                indent=2,
            )
            + "\n"
        )
    selection_path.write_text(
        json.dumps(
            {
                "job_name": args.job_name,
                "repo": repository,
                "case_source": str(case_source_path),
                "case_source_sha256": sha256_file(case_source_path),
                "psgen_source": str(args.psgen),
                "psgen_sha256": sha256_file(args.psgen),
                "concurrency": concurrency,
                "validation_sources": {
                    source: sum(
                        task["validation_source"] == source for task in tasks
                    )
                    for source in ("generation", "reverify")
                },
                "selection": tasks,
            },
            indent=2,
        )
        + "\n"
    )
    print(json.dumps({"config": str(config_path) if config_path else None, "selection": tasks}, indent=2))


if __name__ == "__main__":
    main()
