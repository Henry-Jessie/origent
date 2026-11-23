#!/usr/bin/env python3
"""Convert public OriGent v3 SFT trajectory JSONL shards into Miles canonical SFT inputs.

Produces `OUT_DIR/train.jsonl`, `OUT_DIR/canonical-tokens.u32`, and `OUT_DIR/summary.json`
ready to pass directly as `TRAIN_DATA=OUT_DIR/train.jsonl` to
`training/sft/recipes/train_sft_qwen36_35ba3b.sh` (`WholeSFTRollout`).

Example:
  python3 training/sft/render_v3_sft_tokens.py \
    --input /path/to/OriGent-SFT-Data/trajectories \
    --tokenizer /path/to/Qwen3.6-35B-A3B \
    --output-dir ./train_data \
    --max-reasoning-tokens 8192 \
    --max-seq-len 262144 \
    --workers 16
"""

from __future__ import annotations

from array import array
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import argparse
import json
from pathlib import Path
import sys

from hwe_native_sft_tokens import render_row, row_statistics


_TOKENIZER = None
_REASONING_TOKENIZER = None
_MAX_REASONING_TOKENS = 8192


def _init_worker(tokenizer_path: str, max_reasoning_tokens: int) -> None:
    from tokenizers import Tokenizer
    from transformers import AutoTokenizer

    global _TOKENIZER, _REASONING_TOKENIZER, _MAX_REASONING_TOKENS
    _TOKENIZER = AutoTokenizer.from_pretrained(tokenizer_path, local_files_only=True)
    tok_json = Path(tokenizer_path) / "tokenizer.json"
    _REASONING_TOKENIZER = Tokenizer.from_file(str(tok_json)) if tok_json.is_file() else None
    _MAX_REASONING_TOKENS = max_reasoning_tokens


def _reasoning_token_len(text: str) -> int:
    if _REASONING_TOKENIZER is not None:
        return len(_REASONING_TOKENIZER.encode(text, add_special_tokens=False).ids)
    return len(_TOKENIZER.encode(text, add_special_tokens=False))


def _apply_turn_masks(row: dict) -> dict:
    messages = []
    for msg in row["messages"]:
        if msg.get("role") == "assistant" and msg.get("step_loss_mask") == 1:
            reasoning = (msg.get("reasoning_content") or "").strip()
            if not reasoning:
                msg = {**msg, "step_loss_mask": 0}
            elif _MAX_REASONING_TOKENS > 0 and _reasoning_token_len(reasoning) > _MAX_REASONING_TOKENS:
                msg = {**msg, "step_loss_mask": 0}
        messages.append(msg)
    return {**row, "messages": messages}


def _render_line(line: str):
    row = _apply_turn_masks(json.loads(line))
    rendered = render_row(_TOKENIZER, row)
    stats = row_statistics(rendered)
    meta = row["metadata"]
    item = {
        "segment_id": meta["segment_id"],
        "instance_id": meta["instance_id"],
        "canonical_length": len(rendered["ids"]),
        "tokens": len(rendered["ids"]),
        "supervised_ranges": [[t["start"], t["end"]] for t in rendered["targets"]],
        "split_indices": [t["split"]["index"] for t in rendered["targets"] if t["split"] is not None],
    }
    return item, array("I", rendered["ids"]).tobytes(), stats


def _resolve_inputs(inputs: list[Path]) -> list[Path]:
    files: list[Path] = []
    for path in inputs:
        if path.is_dir():
            files.extend(sorted(path.glob("*.jsonl")))
        elif path.is_file():
            files.append(path)
        else:
            raise FileNotFoundError(path)
    if not files:
        raise ValueError("No .jsonl files found in --input")
    return files


def _iter_lines(files: list[Path]):
    for path in files:
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    yield line


def main() -> int:
    assert sys.byteorder == "little", "canonical-tokens.u32 requires little-endian host"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        nargs="+",
        required=True,
        help="v3 JSONL shard file(s) or directory containing train-*.jsonl.",
    )
    parser.add_argument(
        "--tokenizer",
        type=Path,
        required=True,
        help="Local Hugging Face tokenizer directory (e.g., Qwen3.6-35B-A3B).",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--max-reasoning-tokens",
        type=int,
        default=8192,
        help="Mask assistant turns whose reasoning exceeds this limit (0 disables).",
    )
    parser.add_argument(
        "--max-seq-len",
        type=int,
        default=262144,
        help="Skip segments longer than this token limit.",
    )
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()

    shard_files = _resolve_inputs(args.input)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    train_path = args.output_dir / "train.jsonl"
    tokens_path = args.output_dir / "canonical-tokens.u32"
    summary_path = args.output_dir / "summary.json"

    offset = 0
    totals = Counter()
    kept_cases = set()
    kept_segments = 0
    skipped_over_len = 0
    skipped_zero_sup = 0

    with (
        train_path.open("w", encoding="utf-8") as train_fh,
        tokens_path.open("wb") as tok_fh,
        ProcessPoolExecutor(
            max_workers=args.workers,
            initializer=_init_worker,
            initargs=(str(args.tokenizer), args.max_reasoning_tokens),
        ) as pool,
    ):
        for item, blob, stats in pool.map(_render_line, _iter_lines(shard_files), chunksize=2):
            if item["tokens"] > args.max_seq_len:
                skipped_over_len += 1
                continue
            if stats["supervised_tokens"] == 0:
                skipped_zero_sup += 1
                continue
            assert not item["split_indices"], f"Unexpected split boundary in {item['segment_id']}"
            tok_fh.write(blob)
            item["token_offset"] = offset
            offset += len(blob) // 4
            train_fh.write(
                json.dumps(
                    {"input": [{"role": "user", "content": item["segment_id"]}], "metadata": item},
                    ensure_ascii=False,
                )
                + "\n"
            )
            kept_cases.add(item["instance_id"])
            kept_segments += 1
            totals["tokens"] += stats["tokens"]
            totals["supervised_tokens"] += stats["supervised_tokens"]
            totals["supervised_turns"] += stats["supervised_turns"]
            if kept_segments % 250 == 0:
                print(
                    json.dumps({"segments": kept_segments, **totals}),
                    flush=True,
                )

    summary = {
        "shards": len(shard_files),
        "tokenizer": str(args.tokenizer),
        "max_reasoning_tokens": args.max_reasoning_tokens,
        "max_seq_len": args.max_seq_len,
        "kept_cases": len(kept_cases),
        "kept_segments": kept_segments,
        "skipped_over_max_seq_len": skipped_over_len,
        "skipped_zero_supervised": skipped_zero_sup,
        **totals,
    }
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
