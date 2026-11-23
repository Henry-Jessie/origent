#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import tarfile
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


FORMAT_VERSION = "hwe-opencode-trajectory-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def load_accepted(paths: list[Path]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for path in paths:
        for row in read_jsonl(path):
            case_id = row["case_id"]
            if case_id in rows:
                raise ValueError(f"duplicate accepted case: {case_id}")
            rows[case_id] = row
    return rows


def source_workdir(row: dict[str, Any]) -> str:
    workdir = row.get("workdir")
    if isinstance(workdir, str) and workdir:
        return workdir
    result = row.get("result")
    if isinstance(result, dict):
        workdir = result.get("workdir")
        if isinstance(workdir, str) and workdir:
            return workdir
    reverify = row.get("reverify")
    if isinstance(reverify, dict):
        metadata = reverify.get("metadata")
        if isinstance(metadata, dict):
            workdir = metadata.get("workdir")
            if isinstance(workdir, str) and workdir:
                return workdir
    raise ValueError(f"accepted row has no workdir: {row.get('case_id')}")


def strict_success(trial: Path) -> bool:
    result = read_json(trial / "result.json")
    reward_path = trial / "verifier" / "reward.txt"
    trajectory = trial / "agent" / "trajectory.json"
    patch = trial / "verifier" / "model.patch"
    return (
        reward_path.is_file()
        and reward_path.read_text().strip() in {"1", "1.0"}
        and result.get("exception_info") is None
        and not (trial / "exception.txt").is_file()
        and trajectory.is_file()
        and trajectory.stat().st_size > 0
        and patch.is_file()
        and patch.stat().st_size > 0
        and (trial / "verifier" / "target.log").is_file()
        and (trial / "verifier" / "regression.log").is_file()
    )


def normalize_text(value: str | None) -> str:
    return value or ""


def normalize_agent_text(value: str | None) -> str:
    text = normalize_text(value)
    return "" if text == "(tool use)" else text


def js_date(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    weekdays = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    return f"{weekdays[parsed.weekday()]} {months[parsed.month - 1]} {parsed.day:02d} {parsed.year}"


def build_system(base: str, workdir: str, started_at: str, model_name: str) -> str:
    display_name = model_name.rsplit("/", 1)[-1]
    lines = [
        f"You are powered by the model named {display_name}. "
        f"The exact model ID is {model_name}",
        "Here is some useful information about the environment you are running in:",
        "<env>",
        f"  Working directory: {workdir}",
        f"  Workspace root folder: {workdir}",
        "  Is directory a git repo: yes",
        "  Platform: linux",
        f"  Today's date: {js_date(started_at)}",
        "</env>",
    ]
    environment = "\n".join(lines)
    return f"{base}\n{environment}"


def iso_millis(value: int | None) -> str | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()


def read_opencode_session(database: Path):
    """Read one consistent logical snapshot, including uncheckpointed WAL pages."""
    connection = sqlite3.connect(database.resolve().as_uri()+"?mode=ro", uri=True)
    connection.execute("BEGIN")
    parts: dict[str, list[dict[str, Any]]] = {}
    messages: dict[str, dict[str, Any]] = {}
    message_order: list[str] = []
    try:
        sessions = connection.execute("select id,parent_id,agent from session").fetchall()
        if len(sessions) != 1 or sessions[0][1:] != (None, "build"):
            raise ValueError(f"unexpected OpenCode sessions for {database}: {sessions}")
        session_id = sessions[0][0]
        for message_id, data in connection.execute(
            "select id,data from message where session_id=? order by time_created,id", (session_id,)
        ):
            messages[message_id] = json.loads(data)
            message_order.append(message_id)
        for message_id, data in connection.execute(
            "select message_id,data from part where session_id=? order by time_created,id", (session_id,)
        ):
            parts.setdefault(message_id, []).append(json.loads(data))
    finally:
        connection.close()
    return session_id, message_order, messages, parts


def db_state(trial: Path, session_id: str):
    database = trial / "agent" / "opencode" / "xdg-data" / "opencode" / "opencode.db"
    actual_id, order, messages, parts = read_opencode_session(database)
    if actual_id != session_id:
        raise ValueError(f"session mismatch: {actual_id} != {session_id}")
    return opencode_state(order, messages, parts)


def opencode_state(message_order, messages, parts):

    tools: dict[str, dict[str, Any]] = {}
    compactions: list[dict[str, Any]] = []
    assistant_messages: list[dict[str, Any]] = []
    compaction_triggers = {
        message_id: next(
            part for part in parts.get(message_id, []) if part.get("type") == "compaction"
        )
        for message_id in message_order
        if any(part.get("type") == "compaction" for part in parts.get(message_id, []))
    }
    for index, message_id in enumerate(message_order):
        message = messages[message_id]
        message_parts = parts.get(message_id, [])
        is_compaction = message.get("role") == "assistant" and (
            message.get("agent") == "compaction"
            or message.get("mode") == "compaction"
        )
        if message.get("role") == "assistant":
            assistant_messages.append(
                {
                    "message_id": message_id,
                    "finish": message.get("finish"),
                    "is_compaction": is_compaction,
                }
            )
        if is_compaction:
            message_time = message.get("time") or {}
            trigger = compaction_triggers.get(message.get("parentID"))
            if trigger is None:
                raise ValueError(
                    f"compaction assistant has no compaction trigger: {message_id}"
                )
            continuation_user = None
            for later_id in message_order[index + 1 :]:
                later = messages[later_id]
                if later.get("role") != "user":
                    continue
                later_parts = parts.get(later_id, [])
                if not any(
                    part.get("type") == "text"
                    and part.get("synthetic") is True
                    and (part.get("metadata") or {}).get("compaction_continue") is True
                    for part in later_parts
                ):
                    continue
                content = "\n".join(
                    part.get("text", "")
                    for part in later_parts
                    if part.get("type") == "text"
                )
                if not content:
                    continue
                later_time = later.get("time") or {}
                continuation_user = {
                    "message_id": later_id,
                    "content": content,
                    "created_at": iso_millis(later_time.get("created")),
                }
                break
            summary_parts = [
                part["text"].strip()
                for part in message_parts
                if part.get("type") == "text"
                and isinstance(part.get("text"), str)
                and part["text"].strip()
            ]
            compactions.append(
                {
                    "type": "compaction",
                    "role": "assistant",
                    "message_id": message_id,
                    "parent_id": message.get("parentID"),
                    "created_at": iso_millis(message_time.get("created")),
                    "completed_at": iso_millis(message_time.get("completed")),
                    "finish": message.get("finish"),
                    "error": message.get("error"),
                    "summary": message.get("summary"),
                    "tail_start_id": trigger.get("tail_start_id"),
                    "compaction_auto": trigger.get("auto"),
                    "compaction_overflow": trigger.get("overflow"),
                    "trigger_message_id": message.get("parentID"),
                    "trigger_content": "What did we do so far?",
                    "content": "\n\n".join(summary_parts),
                    "reasoning_content": "\n\n".join(
                        part["text"]
                        for part in message_parts
                        if part.get("type") == "reasoning" and part.get("text")
                    ),
                    "continuation_user": continuation_user,
                }
            )
            event = compactions[-1]
            event["compaction_completed"] = (
                message.get("summary") is True
                and event["finish"] is not None
                and event["error"] is None
            )
            event["summary_valid"] = (
                event["compaction_completed"]
                and event["finish"] == "stop"
                and bool(event["content"].strip())
            )
        for part in message_parts:
            if part.get("type") == "tool":
                tools[part["callID"]] = part
    audit = {
        "session_count": 1,
        "parent_session_count": 0,
        "compaction_message_count": len(compactions),
    }
    return tools, compactions, assistant_messages, audit


def normalize_arguments(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        parsed = json.loads(value)
        if isinstance(parsed, dict):
            return parsed
    raise ValueError(f"tool arguments are not an object: {value!r}")


def extract_archive(archive_path: Path, destination: Path) -> None:
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            if not member.isfile():
                continue
            relative = PurePosixPath(member.name)
            parts = tuple(part for part in relative.parts if part not in {"", "."})
            if relative.is_absolute() or ".." in parts:
                raise ValueError(f"unsafe archive member: {member.name}")
            target = destination.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise ValueError(f"archive member has no data: {member.name}")
            target.write_bytes(source.read())


def archive_trajectory(trial: Path) -> dict[str, Any]:
    database = trial / "agent" / "opencode" / "xdg-data" / "opencode" / "opencode.db"
    connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    sessions = connection.execute("select id,parent_id,agent from session").fetchall()
    if len(sessions) != 1 or sessions[0][1:] != (None, "build"):
        raise ValueError(f"unexpected archived OpenCode sessions: {sessions}")
    session_id = sessions[0][0]
    messages: list[tuple[str, dict[str, Any]]] = []
    parts: dict[str, list[dict[str, Any]]] = {}
    for message_id, data in connection.execute(
        "select id,data from message where session_id=? order by time_created,id",
        (session_id,),
    ):
        messages.append((message_id, json.loads(data)))
    for message_id, data in connection.execute(
        "select message_id,data from part where session_id=? order by time_created,id",
        (session_id,),
    ):
        parts.setdefault(message_id, []).append(json.loads(data))
    connection.close()

    config = read_json(
        trial / "agent" / "opencode" / "xdg-config" / "opencode" / "opencode.json"
    )
    version = (trial / "agent" / "opencode-version.txt").read_text().strip()
    model_name = config["model"]
    steps: list[dict[str, Any]] = []
    prompt_tokens = 0
    completion_tokens = 0
    cached_tokens = 0
    for message_id, message in messages:
        message_parts = parts.get(message_id, [])
        role = message.get("role")
        message_time = message.get("time") or {}
        timestamp = iso_millis(message_time.get("completed") or message_time.get("created"))
        if role == "user":
            if any(
                part.get("type") == "text"
                and part.get("synthetic") is True
                and (part.get("metadata") or {}).get("compaction_continue") is True
                for part in message_parts
            ):
                continue
            text = "\n\n".join(
                part.get("text", "")
                for part in message_parts
                if part.get("type") == "text"
            )
            if text:
                steps.append(
                    {
                        "step_id": len(steps) + 1,
                        "timestamp": timestamp,
                        "source": "user",
                        "message": text,
                    }
                )
            continue
        if role != "assistant":
            continue

        tool_calls = []
        for part in message_parts:
            if part.get("type") != "tool":
                continue
            tool_calls.append(
                {
                    "tool_call_id": part["callID"],
                    "function_name": part["tool"],
                    "arguments": (part.get("state") or {}).get("input") or {},
                }
            )
        text = "\n\n".join(
            part.get("text", "")
            for part in message_parts
            if part.get("type") == "text"
        )
        reasoning = "\n\n".join(
            part.get("text", "")
            for part in message_parts
            if part.get("type") == "reasoning"
        )
        tokens = message.get("tokens") or {}
        cache = tokens.get("cache") or {}
        message_prompt_tokens = (
            int(tokens.get("input") or 0)
            + int(cache.get("read") or 0)
            + int(cache.get("write") or 0)
        )
        message_completion_tokens = max(
            0, int(tokens.get("total") or 0) - message_prompt_tokens
        )
        prompt_tokens += message_prompt_tokens
        completion_tokens += message_completion_tokens
        cached_tokens += int(cache.get("read") or 0)
        step: dict[str, Any] = {
            "step_id": len(steps) + 1,
            "timestamp": timestamp,
            "source": "agent",
            "model_name": f"{message.get('providerID')}/{message.get('modelID')}",
            "message": text or ("(tool use)" if tool_calls else ""),
            "reasoning_content": reasoning,
            "tool_calls": tool_calls,
            "metrics": {
                "prompt_tokens": message_prompt_tokens,
                "completion_tokens": message_completion_tokens,
                "cached_tokens": int(cache.get("read") or 0),
            },
            "llm_call_count": 1,
        }
        steps.append(step)

    return {
        "schema_version": "ATIF-v1.7",
        "session_id": session_id,
        "agent": {
            "name": "opencode",
            "version": version,
            "model_name": model_name,
        },
        "steps": steps,
        "final_metrics": {
            "total_prompt_tokens": prompt_tokens,
            "total_completion_tokens": completion_tokens,
            "total_cached_tokens": cached_tokens,
            "total_steps": len(steps),
        },
    }


def materialize_archive_trial(case_dir: Path, output_root: Path) -> Path:
    case_id = case_dir.name
    output_dir = case_dir / "outputs"
    trial = output_root / case_id
    (trial / "agent").mkdir(parents=True)
    extract_archive(output_dir / "opencode-trajectory.tar.gz", trial / "agent")
    extract_archive(output_dir / "verifier-artifacts.tar.gz", trial)
    trajectory = archive_trajectory(trial)
    (trial / "agent" / "trajectory.json").write_text(
        json.dumps(trajectory, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    result = {
        "task_id": {"path": case_id},
        "started_at": (trial / "agent" / "started-at.txt").read_text().strip(),
        "finished_at": (trial / "agent" / "finished-at.txt").read_text().strip(),
        "exception_info": None,
    }
    (trial / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return trial


def build_messages(
    trajectory: dict[str, Any],
    system: str,
    tool_parts: dict[str, dict[str, Any]],
    compactions: list[dict[str, Any]],
    assistant_messages: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], Counter[str]]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": system, "select": False}]
    stats: Counter[str] = Counter()
    seen_calls: set[str] = set()
    compactions_by_message = {event["message_id"]: event for event in compactions}
    db_message_to_atif_step: dict[str, int] = {}
    agent_steps = [step for step in trajectory["steps"] if step.get("source") == "agent"]
    if len(agent_steps) != len(assistant_messages):
        raise ValueError(
            f"assistant message count mismatch: ATIF={len(agent_steps)} "
            f"DB={len(assistant_messages)}"
        )
    assistant_index = 0

    for step in trajectory["steps"]:
        source = step.get("source")
        if source == "user":
            messages.append(
                {
                    "role": "user",
                    "content": normalize_text(step.get("message")),
                    "select": False,
                    "source_step": {
                        "format": "atif",
                        "step_id": step.get("step_id"),
                        "timestamp": step.get("timestamp"),
                    },
                }
            )
            stats["user_turns"] += 1
            continue
        if source != "agent":
            raise ValueError(f"unsupported ATIF source: {source!r}")

        db_message = assistant_messages[assistant_index]
        assistant_index += 1
        step_id = step.get("step_id")
        if not isinstance(step_id, int):
            raise ValueError("ATIF agent step has no integer step_id")
        db_message_to_atif_step[db_message["message_id"]] = step_id
        if db_message["is_compaction"]:
            compaction = compactions_by_message[db_message["message_id"]]
            compaction["atif_step_id"] = step_id
            compaction["atif_timestamp"] = step.get("timestamp")
            stats["compaction_steps_excluded"] += 1
            continue

        calls: list[dict[str, Any]] = []
        has_error = False
        for call in step.get("tool_calls") or []:
            call_id = call["tool_call_id"]
            part = tool_parts.get(call_id)
            if part is None:
                raise ValueError(f"missing OpenCode tool part: {call_id}")
            state = part["state"]
            if state["status"] not in {"completed", "error"}:
                raise ValueError(f"unfinished tool call {call_id}: {state['status']}")
            has_error = has_error or state["status"] == "error"
            calls.append(
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": call["function_name"],
                        "arguments": normalize_arguments(call.get("arguments")),
                    },
                }
            )
            seen_calls.add(call_id)

        assistant: dict[str, Any] = {
            "role": "assistant",
            "content": normalize_agent_text(step.get("message")),
            "select": not has_error and db_message["finish"] in {"stop", "tool-calls"},
            "source_step": {
                "format": "atif",
                "step_id": step.get("step_id"),
                "timestamp": step.get("timestamp"),
                "llm_call_count": step.get("llm_call_count"),
                "metrics": step.get("metrics"),
                "finish": db_message["finish"],
            },
        }
        reasoning = step.get("reasoning_content")
        if isinstance(reasoning, str) and reasoning:
            assistant["reasoning_content"] = reasoning
            stats["reasoning_turns"] += 1
        if calls:
            assistant["tool_calls"] = calls
            stats["tool_call_turns"] += 1
        messages.append(assistant)
        stats["assistant_turns"] += 1
        stats["selected_assistant_turns"] += assistant["select"]
        stats["masked_assistant_turns"] += not assistant["select"]

        for call in calls:
            call_id = call["id"]
            state = tool_parts[call_id]["state"]
            content = state.get("output") if state["status"] == "completed" else state.get("error")
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": normalize_text(content),
                    "is_error": state["status"] == "error",
                    "select": False,
                    "source_call": {
                        "format": "opencode-db",
                        "call_id": call_id,
                        "status": state["status"],
                    },
                }
            )
            stats["tool_messages"] += 1
            stats["tool_error_messages"] += state["status"] == "error"

    extra = set(tool_parts) - seen_calls
    if extra:
        raise ValueError(f"OpenCode DB contains unreferenced tool calls: {sorted(extra)}")
    source_step_ids = [
        message.get("source_step", {}).get("step_id")
        for message in messages
        if message.get("source_step", {}).get("step_id") is not None
    ]
    for event in compactions:
        later_ids = [step_id for step_id in source_step_ids if step_id > event["atif_step_id"]]
        event["next_atif_step_id"] = min(later_ids) if later_ids else None
        tail_start_id = event.get("tail_start_id")
        event["tail_start_atif_step_id"] = (
            db_message_to_atif_step[tail_start_id] if tail_start_id is not None else None
        )
    return messages, stats


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-source", type=Path, action="append", required=True)
    parser.add_argument("--assets-dir", type=Path, required=True)
    parser.add_argument("--job", type=Path, action="append", default=[])
    parser.add_argument("--archive-cases", type=Path, action="append", default=[])
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    accepted_paths = args.case_source
    accepted = load_accepted(accepted_paths)
    system_base_path = args.assets_dir / "opencode-system-base.txt"
    tools_path = args.assets_dir / "opencode-tools.json"
    system_base = system_base_path.read_text()
    tools = read_json(tools_path)
    output_path = args.output_dir / "trajectories.jsonl"
    summary_path = args.output_dir / "summary.json"
    output_partial = output_path.with_name(output_path.name + ".partial")
    summary_partial = summary_path.with_name(summary_path.name + ".partial")
    if output_path.exists() or summary_path.exists() or output_partial.exists() or summary_partial.exists():
        raise FileExistsError(args.output_dir)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    temporary = tempfile.TemporaryDirectory(prefix="hwe-archive-export-")
    jobs = list(args.job)
    archive_origins: dict[Path, Path] = {}
    for index, case_root in enumerate(args.archive_cases):
        materialized = Path(temporary.name) / f"archive-{index}"
        materialized.mkdir()
        for agent_archive in sorted(
            case_root.glob("*/*/outputs/opencode-trajectory.tar.gz")
        ):
            case_dir = agent_archive.parents[1]
            if case_dir.name not in accepted:
                continue
            trial = materialize_archive_trial(case_dir, materialized)
            archive_origins[trial] = case_dir
        jobs.append(materialized)
    if not jobs:
        raise ValueError("at least one --job or --archive-cases path is required")

    result_paths = [path for job in jobs for path in sorted(job.glob("*/result.json"))]
    strict_trials: list[tuple[Path, str, dict[str, Any], Path | None]] = []
    for result_path in result_paths:
        trial = result_path.parent
        result = read_json(result_path)
        case_id = Path(result["task_id"]["path"]).name
        if case_id not in accepted or not strict_success(trial):
            continue
        strict_trials.append((trial, case_id, result, archive_origins.get(trial)))
    case_ids = [case_id for _, case_id, _, _ in strict_trials]
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("duplicate strict-success cases across jobs")

    totals: Counter[str] = Counter()
    by_repo: dict[str, Counter[str]] = {}
    with output_partial.open("w", encoding="utf-8") as output:
        for trial, case_id, result, archive_case in sorted(
            strict_trials, key=lambda item: item[1]
        ):
            source = accepted[case_id]
            trajectory_path = trial / "agent" / "trajectory.json"
            trajectory = read_json(trajectory_path)
            workdir = source_workdir(source)
            model_name = trajectory["agent"]["model_name"]
            system = build_system(
                system_base, workdir, result["started_at"], model_name
            )
            tool_parts, compactions, assistant_messages, audit = db_state(
                trial, trajectory["session_id"]
            )
            messages, stats = build_messages(
                trajectory, system, tool_parts, compactions, assistant_messages
            )
            repo = source["repo"]
            repo_stats = by_repo.setdefault(repo, Counter())
            repo_stats.update(stats)
            repo_stats["trajectories"] += 1
            totals.update(stats)
            totals["trajectories"] += 1
            if archive_case is None:
                problem_statement = next(
                    message["content"] for message in messages if message["role"] == "user"
                )
                verifier_paths = {
                    "target_log": str(trial / "verifier" / "target.log"),
                    "regression_log": str(trial / "verifier" / "regression.log"),
                }
                artifact_paths = {
                    "trial_root": str(trial),
                    "trajectory": str(trajectory_path),
                    "patch": str(trial / "verifier" / "model.patch"),
                }
            else:
                problem_statement = (archive_case / "instruction.md").read_text()
                verifier_archive = archive_case / "outputs" / "verifier-artifacts.tar.gz"
                verifier_paths = {
                    "target_log": f"{verifier_archive}::verifier/target.log",
                    "regression_log": f"{verifier_archive}::verifier/regression.log",
                }
                artifact_paths = {
                    "case_root": str(archive_case),
                    "trajectory_archive": str(
                        archive_case / "outputs" / "opencode-trajectory.tar.gz"
                    ),
                    "verifier_archive": str(verifier_archive),
                }
            row = {
                "format_version": FORMAT_VERSION,
                "source_dataset": "hwe-bench",
                "instance_id": case_id,
                "repo": repo,
                "number": source["number"],
                "base_commit": source["base_sha"],
                "problem_statement": problem_statement,
                "messages": messages,
                "tools": tools,
                "pred_patch": (trial / "verifier" / "model.patch").read_text(),
                "context_events": compactions,
                "trajectory_stats": {
                    **dict(stats),
                    "atif_schema": trajectory["schema_version"],
                    "atif_steps": len(trajectory["steps"]),
                    "atif_bytes": trajectory_path.stat().st_size,
                    "subagent_sessions": audit["parent_session_count"],
                    "compaction_messages_excluded": audit["compaction_message_count"],
                },
                "verifier": {
                    "reward": 1,
                    **verifier_paths,
                },
                "agent": {
                    "framework": "opencode",
                    "version": trajectory["agent"]["version"],
                    "model": trajectory["agent"]["model_name"],
                    "session_id": trajectory["session_id"],
                },
                "artifacts": artifact_paths,
            }
            output.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")

    output_partial.replace(output_path)

    summary = {
        "format_version": FORMAT_VERSION,
        "case_sources": [
            {"path": str(path), "sha256": sha256(path)} for path in accepted_paths
        ],
        "jobs": [str(job) for job in args.job],
        "archive_cases": [str(path) for path in args.archive_cases],
        "trajectories": len(strict_trials),
        "stats": dict(totals),
        "by_repo": {repo: dict(stats) for repo, stats in sorted(by_repo.items())},
        "system_base_sha256": sha256(system_base_path),
        "tools_sha256": sha256(tools_path),
        "output": str(output_path),
        "output_sha256": sha256(output_path),
    }
    summary_partial.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    summary_partial.replace(summary_path)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    temporary.cleanup()


if __name__ == "__main__":
    main()
