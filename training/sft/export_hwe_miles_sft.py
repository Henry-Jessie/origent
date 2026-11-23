#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any


SOURCE_FORMAT = "hwe-opencode-trajectory-v1"
OUTPUT_FORMAT = "hwe-miles-sft-v1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def assistant_fingerprint(message: dict[str, Any]) -> str:
    payload = {
        "content": message.get("content", ""),
        "reasoning_content": message.get("reasoning_content", ""),
        "tool_calls": message.get("tool_calls") or [],
    }
    return hashlib.sha256(canonical(payload).encode()).hexdigest()


def source_selected_fingerprints(messages: list[dict[str, Any]]) -> Counter[str]:
    return Counter(
        assistant_fingerprint(message)
        for message in messages
        if message.get("role") == "assistant" and message.get("select") is True
    )


def miles_selected_fingerprints(rows: list[dict[str, Any]]) -> Counter[str]:
    return Counter(
        assistant_fingerprint(message)
        for row in rows
        for message in row["messages"]
        if message.get("role") == "assistant" and message.get("step_loss_mask") == 1
    )


def source_step_id(message: dict[str, Any]) -> int | None:
    source = message.get("source_step")
    if not isinstance(source, dict):
        return None
    step_id = source.get("step_id")
    return step_id if isinstance(step_id, int) else None


def sanitize_message(message: dict[str, Any]) -> dict[str, Any]:
    role = message.get("role")
    if role not in {"system", "user", "assistant", "tool"}:
        raise ValueError(f"unsupported message role: {role!r}")
    output: dict[str, Any] = {
        "role": role,
        "content": message.get("content", ""),
        "step_loss_mask": int(role == "assistant" and message.get("select") is True),
    }
    if role == "assistant":
        reasoning = message.get("reasoning_content")
        if isinstance(reasoning, str) and reasoning:
            output["reasoning_content"] = reasoning
        calls = message.get("tool_calls")
        if calls:
            output["tool_calls"] = deepcopy(calls)
    if role == "tool":
        call_id = message.get("tool_call_id")
        if not isinstance(call_id, str) or not call_id:
            raise ValueError("tool message has no tool_call_id")
        output["tool_call_id"] = call_id
    return output


def masked_context(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output = []
    for message in messages:
        converted = sanitize_message(message)
        converted["step_loss_mask"] = 0
        output.append(converted)
    return output


def compact_context(event: dict[str, Any]) -> list[dict[str, Any]]:
    continuation = event["continuation_user"]
    context = [{"role": "user", "content": event["trigger_content"], "step_loss_mask": 0}]
    if event["summary_valid"]:
        summary = {"role": "assistant", "content": event["content"], "step_loss_mask": 0}
        if event.get("reasoning_content"):
            summary["reasoning_content"] = event["reasoning_content"]
        context.append(summary)
    context.append(
        {"role": "user", "content": continuation["content"], "step_loss_mask": 0}
    )
    return context


def compaction_boundaries(
    messages: list[dict[str, Any]], events: list[dict[str, Any]]
) -> list[tuple[int, int]]:
    boundaries: list[tuple[int, int]] = []
    for event in events:
        next_step_id = event.get("next_atif_step_id")
        if not isinstance(next_step_id, int):
            raise ValueError(f"compaction event has no next ATIF step: {event.get('message_id')}")
        boundary = next(
            (
                index
                for index, message in enumerate(messages)
                if source_step_id(message) == next_step_id
            ),
            None,
        )
        if boundary is None:
            raise ValueError(f"next ATIF step is absent from messages: {next_step_id}")
        tail_step_id = event.get("tail_start_atif_step_id")
        if tail_step_id is None:
            tail_boundary = boundary
        else:
            tail_boundary = next(
                (
                    index
                    for index, message in enumerate(messages)
                    if source_step_id(message) == tail_step_id
                ),
                None,
            )
            if tail_boundary is None:
                raise ValueError(f"tail ATIF step is absent from messages: {tail_step_id}")
        if tail_boundary > boundary:
            raise ValueError(
                f"tail starts after compaction boundary: {tail_step_id} > {next_step_id}"
            )
        boundaries.append((tail_boundary, boundary))
    next_boundaries = [boundary for _, boundary in boundaries]
    if next_boundaries != sorted(set(next_boundaries)):
        raise ValueError(f"compaction boundaries are not strictly increasing: {next_boundaries}")
    return boundaries


def segment_metadata(
    row: dict[str, Any],
    *,
    segment_id: str,
    segment_index: int,
    source_line: int,
    event: dict[str, Any] | None,
) -> dict[str, Any]:
    metadata = {
        "format_version": OUTPUT_FORMAT,
        "source_format": row["format_version"],
        "source_line": source_line,
        "instance_id": row["instance_id"],
        "segment_id": segment_id,
        "segment_index": segment_index,
        "repo": row.get("repo"),
        "number": row.get("number"),
        "base_commit": row.get("base_commit"),
        "source_trial": (row.get("artifacts") or {}).get("trial_root"),
        "source_session_id": (row.get("agent") or {}).get("session_id"),
    }
    if event is not None:
        continuation = event["continuation_user"]
        metadata["compaction"] = {
            "message_id": event["message_id"],
            "atif_step_id": event["atif_step_id"],
            "tail_start_atif_step_id": event.get("tail_start_atif_step_id"),
            "summary_valid": event["summary_valid"],
            "continuation_user_message_id": continuation["message_id"],
        }
    return metadata


def build_segments(row: dict[str, Any], source_line: int = 1) -> list[dict[str, Any]]:
    if row.get("format_version") != SOURCE_FORMAT:
        raise ValueError(f"unsupported source format: {row.get('format_version')!r}")
    instance_id = row.get("instance_id")
    if not isinstance(instance_id, str) or not instance_id:
        raise ValueError("source row has no instance_id")
    messages = row.get("messages")
    tools = row.get("tools")
    if not isinstance(messages, list) or not messages:
        raise ValueError(f"{instance_id}: messages must be a non-empty list")
    if messages[0].get("role") != "system":
        raise ValueError(f"{instance_id}: leading system message is missing")
    if not isinstance(tools, list) or not tools:
        raise ValueError(f"{instance_id}: tools must be a non-empty list")
    events = sorted(
        row.get("context_events") or [], key=lambda event: event.get("atif_step_id", -1)
    )
    boundaries = compaction_boundaries(messages, events)

    candidates: list[tuple[list[dict[str, Any]], dict[str, Any] | None]] = []
    if not events:
        candidates.append((messages, None))
    else:
        candidates.append((messages[: boundaries[0][1]], None))
        for index, event in enumerate(events):
            tail_start, boundary = boundaries[index]
            end = boundaries[index + 1][1] if index + 1 < len(boundaries) else len(messages)
            context = compact_context(event)
            raw = [
                messages[0],
                *context[:-1],
                *masked_context(messages[tail_start:boundary]),
                context[-1],
                *messages[boundary:end],
            ]
            candidates.append((raw, event))

    output: list[dict[str, Any]] = []
    compacted = bool(events)
    for candidate_index, (candidate, event) in enumerate(candidates):
        converted = [
            message if "step_loss_mask" in message else sanitize_message(message)
            for message in candidate
        ]
        selected = sum(
            message["role"] == "assistant" and message["step_loss_mask"] == 1
            for message in converted
        )
        if selected == 0:
            continue
        suffix = f"compact-{candidate_index + 1}" if compacted else "segment-1"
        segment_id = f"{instance_id}::{suffix}"
        output.append(
            {
                "messages": converted,
                "tools": deepcopy(tools),
                "metadata": segment_metadata(
                    row,
                    segment_id=segment_id,
                    segment_index=candidate_index,
                    source_line=source_line,
                    event=event,
                ),
            }
        )

    if not output:
        raise ValueError(f"{instance_id}: no supervised segment")
    for segment in output:
        segment["metadata"]["segment_count"] = len(output)
    expected = source_selected_fingerprints(messages)
    actual = miles_selected_fingerprints(output)
    if expected != actual:
        raise ValueError(
            f"{instance_id}: selected assistant fingerprint mismatch: "
            f"source={sum(expected.values())} output={sum(actual.values())}"
        )
    return output


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert HWE trajectories to Miles SFT JSONL.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.output.exists() or args.summary.exists():
        raise FileExistsError(args.output if args.output.exists() else args.summary)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    partial = args.output.with_name(args.output.name + ".partial")
    summary_partial = args.summary.with_name(args.summary.name + ".partial")
    if partial.exists():
        raise FileExistsError(partial)
    if summary_partial.exists():
        raise FileExistsError(summary_partial)

    stats: Counter[str] = Counter()
    by_repo: dict[str, Counter[str]] = {}
    segment_ids: set[str] = set()
    with args.input.open(encoding="utf-8") as source, partial.open("w", encoding="utf-8") as target:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            segments = build_segments(row, line_number)
            stats["source_trajectories"] += 1
            stats["output_segments"] += len(segments)
            stats["compacted_trajectories"] += bool(row.get("context_events"))
            repo = str(row.get("repo") or "unknown")
            repo_stats = by_repo.setdefault(repo, Counter())
            repo_stats["source_trajectories"] += 1
            repo_stats["output_segments"] += len(segments)
            for segment in segments:
                segment_id = segment["metadata"]["segment_id"]
                if segment_id in segment_ids:
                    raise ValueError(f"duplicate segment_id: {segment_id}")
                segment_ids.add(segment_id)
                selected = sum(
                    message["role"] == "assistant" and message["step_loss_mask"] == 1
                    for message in segment["messages"]
                )
                stats["selected_assistant_turns"] += selected
                repo_stats["selected_assistant_turns"] += selected
                target.write(json.dumps(segment, ensure_ascii=False, sort_keys=True) + "\n")

    partial.replace(args.output)
    summary = {
        "format_version": OUTPUT_FORMAT,
        "input": str(args.input),
        "input_sha256": sha256(args.input),
        "output": str(args.output),
        "output_sha256": sha256(args.output),
        "stats": dict(stats),
        "by_repo": {repo: dict(counts) for repo, counts in sorted(by_repo.items())},
    }
    summary_partial.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    summary_partial.replace(args.summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
