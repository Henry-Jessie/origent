#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import queue
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from test_patch_rules import split_patch_by_test_paths


DEFAULT_TOKEN_FILE: Path | None = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch PR diffs and split gold/test patches by path rules.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tokens", type=Path, default=DEFAULT_TOKEN_FILE, help="Optional newline-delimited GitHub token file.")
    parser.add_argument("--token-env", default="GITHUB_TOKENS")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--request-timeout", type=float, default=60.0)
    parser.add_argument("--max-retries", type=int, default=5)
    parser.add_argument("--requests-per-token-per-hour", type=float, default=4500.0)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--shuffle", action="store_true")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--progress-every", type=int, default=100)
    return parser.parse_args()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_tokens(args: argparse.Namespace) -> list[str]:
    values: list[str] = []
    if args.tokens and args.tokens.exists():
        values.extend(
            line.strip()
            for line in args.tokens.read_text().splitlines()
            if line.strip() and not line.strip().startswith("#")
        )
    env_value = os.environ.get(args.token_env, "")
    if env_value:
        values.extend(x.strip() for x in env_value.replace(",", "\n").splitlines() if x.strip())
    return list(dict.fromkeys(values))


class TokenLimiter:
    def __init__(self, tokens: list[str], interval_sec: float) -> None:
        self.tokens = tokens
        self.interval_sec = max(interval_sec, 0.0)
        self.next_available = [time.monotonic()] * len(tokens)
        self.lock = threading.Lock()

    def acquire(self) -> tuple[str, float]:
        with self.lock:
            index = min(range(len(self.tokens)), key=lambda item: self.next_available[item])
            now = time.monotonic()
            ready_at = self.next_available[index]
            wait_sec = max(ready_at - now, 0.0)
            self.next_available[index] = max(ready_at, now) + self.interval_sec
            return self.tokens[index], wait_sec


def encode_repo(repo: str) -> str:
    owner, name = repo.split("/", 1)
    return urllib.parse.quote(owner, safe="") + "/" + urllib.parse.quote(name, safe="")


def task_key(row: dict[str, Any]) -> str:
    return f"{row.get('repo')}#{row.get('number')}"


def read_done_keys(paths: list[Path]) -> set[str]:
    done: set[str] = set()
    for path in paths:
        if not path.exists():
            continue
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                key = row.get("task_key") or task_key(row)
                if key and "None" not in key:
                    done.add(key)
    return done


def load_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def build_sources(row: dict[str, Any]) -> list[tuple[str, str]]:
    repo = row.get("repo") or ""
    base_sha = row.get("base_sha") or (row.get("base") or {}).get("sha")
    head_sha = row.get("head_sha") or (row.get("head") or {}).get("sha")
    sources: list[tuple[str, str]] = []
    if repo and base_sha and head_sha:
        sources.append(("compare", f"https://api.github.com/repos/{encode_repo(repo)}/compare/{base_sha}...{head_sha}"))
    if row.get("diff_url"):
        sources.append(("diff_url", str(row["diff_url"])))
    if row.get("patch_url"):
        sources.append(("patch_url", str(row["patch_url"])))
    return sources


def request_diff(url: str, token: str | None, timeout: float) -> tuple[str, dict[str, str]]:
    headers = {
        "Accept": "application/vnd.github.v3.diff",
        "User-Agent": "origent-pr-diff-fetcher",
    }
    if "api.github.com" in url:
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        text = response.read().decode("utf-8", errors="replace")
        return text, dict(response.headers)


def sleep_for_rate_limit(exc: urllib.error.HTTPError, attempt: int) -> None:
    retry_after = exc.headers.get("Retry-After")
    reset = exc.headers.get("X-RateLimit-Reset")
    if retry_after:
        wait = float(retry_after) + random.uniform(1, 3)
    elif reset and exc.code in {403, 429}:
        wait = float(reset) - time.time() + random.uniform(1, 3)
    else:
        wait = min(2 ** attempt + random.random(), 30)
    time.sleep(min(max(wait, 1), 180))


def fetch_diff(
    row: dict[str, Any],
    tokens: list[str],
    token_index: int,
    args: argparse.Namespace,
    limiter: TokenLimiter | None,
) -> tuple[str, str, int | None]:
    sources = build_sources(row)
    if not sources:
        raise RuntimeError("no_diff_source")
    last_error = ""
    for source_name, url in sources:
        for attempt in range(args.max_retries):
            token = None
            if limiter:
                token, wait_sec = limiter.acquire()
                if wait_sec:
                    time.sleep(wait_sec)
            elif tokens:
                token = tokens[(token_index + attempt) % len(tokens)]
            try:
                text, headers = request_diff(url, token, args.request_timeout)
                return strip_to_first_diff(text), source_name, header_int(headers.get("X-RateLimit-Remaining"))
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")[:500]
                last_error = f"{source_name} HTTP {exc.code}: {body}"
                if exc.code == 404:
                    break
                sleep_for_rate_limit(exc, attempt)
            except Exception as exc:  # noqa: BLE001 - keep batch alive.
                last_error = f"{source_name} {type(exc).__name__}: {exc}"
                time.sleep(min(2 ** attempt + random.random(), 30))
    raise RuntimeError(last_error)


def header_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def strip_to_first_diff(text: str) -> str:
    if text.startswith("diff --git "):
        return text
    idx = text.find("\ndiff --git ")
    if idx >= 0:
        return text[idx + 1 :]
    return text


def count_changed_lines(patch: str) -> tuple[int, int]:
    added = 0
    removed = 0
    for line in patch.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def process_one(
    row: dict[str, Any],
    tokens: list[str],
    idx: int,
    args: argparse.Namespace,
    limiter: TokenLimiter | None,
) -> dict[str, Any]:
    started = time.time()
    key = task_key(row)
    try:
        patch, source, rate_remaining = fetch_diff(row, tokens, idx, args, limiter)
        if not patch.strip():
            return {
                "ok": False,
                "drop_reason": "empty_patch",
                "task_key": key,
                "repo": row.get("repo"),
                "number": row.get("number"),
                "duration_sec": round(time.time() - started, 3),
            }
        split = split_patch_by_test_paths(patch, repo=row.get("repo"), language=row.get("seed_language") or row.get("language"))
        gold_patch = split["gold_patch"]
        test_patch = split["test_patch"]
        lines_added, lines_removed = count_changed_lines(patch)
        gold_added, gold_removed = count_changed_lines(gold_patch)
        test_added, test_removed = count_changed_lines(test_patch)
        files = split["files"]
        if not gold_patch.strip():
            return {
                "ok": False,
                "drop_reason": "empty_gold_patch",
                "task_key": key,
                "repo": row.get("repo"),
                "number": row.get("number"),
                "diff_source": source,
                "modified_files": [file.get("path") for file in files],
                "test_file_count": split["test_file_count"],
                "gold_file_count": split["gold_file_count"],
                "duration_sec": round(time.time() - started, 3),
            }
        result = dict(row)
        result.update(
            {
                "task_key": key,
                "gold_patch": gold_patch,
                "test_patch": test_patch,
                "patch": gold_patch,
                "modified_files": [file.get("path") for file in files],
                "s05_patch_files": files,
                "lines_added": lines_added,
                "lines_removed": lines_removed,
                "gold_lines_added": gold_added,
                "gold_lines_removed": gold_removed,
                "test_lines_added": test_added,
                "test_lines_removed": test_removed,
                "test_file_count": split["test_file_count"],
                "gold_file_count": split["gold_file_count"],
                "has_test_patch": bool(test_patch.strip()),
                "s05": {
                    "fetch_status": "ok",
                    "diff_source": source,
                    "rate_limit_remaining": rate_remaining,
                    "duration_sec": round(time.time() - started, 3),
                    "fetched_at": now_iso(),
                },
            }
        )
        return {"ok": True, "row": result, "task_key": key}
    except Exception as exc:  # noqa: BLE001 - keep batch alive.
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "task_key": key,
            "repo": row.get("repo"),
            "number": row.get("number"),
            "duration_sec": round(time.time() - started, 3),
        }


def write_json_line(handle: Any, row: dict[str, Any]) -> None:
    handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    handle.flush()


def main() -> None:
    args = parse_args()
    tokens = read_tokens(args)
    if not tokens:
        raise SystemExit("No GitHub tokens found. Provide --tokens or GITHUB_TOKENS.")
    interval_sec = 3600.0 / args.requests_per_token_per_hour if args.requests_per_token_per_hour > 0 else 0.0
    limiter = TokenLimiter(tokens, interval_sec) if interval_sec else None

    args.output_dir.mkdir(parents=True, exist_ok=True)
    raw_out = args.output_dir / "s05_raw_patches.jsonl"
    dropped_out = args.output_dir / "s05_dropped.jsonl"
    errors_out = args.output_dir / "s05_errors.jsonl"
    summary_out = args.output_dir / "s05_summary.json"

    done_keys = read_done_keys([raw_out, dropped_out, errors_out])
    rows = [row for row in load_rows(args.input) if task_key(row) not in done_keys]
    if args.shuffle:
        random.Random(args.seed).shuffle(rows)
    if args.limit is not None:
        rows = rows[: args.limit]

    q: queue.Queue[tuple[int, dict[str, Any]] | None] = queue.Queue()
    for idx, row in enumerate(rows):
        q.put((idx, row))
    for _ in range(max(1, args.workers)):
        q.put(None)

    lock = threading.Lock()
    counters = Counter()
    repo_counters: dict[str, Counter[str]] = defaultdict(Counter)
    rule_counters = Counter()
    kind_counters = Counter()
    layer_counters = Counter()
    started = time.time()

    raw_handle = raw_out.open("a", encoding="utf-8")
    dropped_handle = dropped_out.open("a", encoding="utf-8")
    errors_handle = errors_out.open("a", encoding="utf-8")

    def worker() -> None:
        while True:
            item = q.get()
            if item is None:
                return
            idx, row = item
            result = process_one(row, tokens, idx, args, limiter)
            repo = result.get("repo") or (result.get("row") or {}).get("repo") or ""
            with lock:
                if result.get("ok"):
                    out_row = result["row"]
                    write_json_line(raw_handle, out_row)
                    counters["ok"] += 1
                    repo_counters[repo]["ok"] += 1
                    if out_row.get("has_test_patch"):
                        counters["with_test_patch"] += 1
                    else:
                        counters["without_test_patch"] += 1
                    for file in out_row.get("s05_patch_files") or []:
                        if file.get("is_test"):
                            rule_counters[file.get("rule") or "unknown"] += 1
                            kind_counters[file.get("kind") or "unknown"] += 1
                            layer_counters[file.get("layer") or "unknown"] += 1
                else:
                    if result.get("drop_reason"):
                        write_json_line(dropped_handle, result)
                        counters["dropped"] += 1
                        counters["drop_" + str(result.get("drop_reason"))] += 1
                        repo_counters[repo]["dropped"] += 1
                    else:
                        write_json_line(errors_handle, result)
                        counters["errors"] += 1
                        repo_counters[repo]["errors"] += 1
                done = counters["ok"] + counters["dropped"] + counters["errors"]
                if done % args.progress_every == 0 or done == len(rows):
                    elapsed = max(time.time() - started, 0.001)
                    print(
                        f"s05_done={done}/{len(rows)} ok={counters['ok']} dropped={counters['dropped']} "
                        f"errors={counters['errors']} with_test={counters['with_test_patch']} "
                        f"without_test={counters['without_test_patch']} rate={done / elapsed:.3f}/s",
                        flush=True,
                    )

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, args.workers))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    raw_handle.close()
    dropped_handle.close()
    errors_handle.close()

    summary = {
        "input": str(args.input),
        "output_dir": str(args.output_dir),
        "tokens": len(tokens),
        "workers": args.workers,
        "requests_per_token_per_hour": args.requests_per_token_per_hour,
        "already_done_before_start": len(done_keys),
        "submitted": len(rows),
        "counters": dict(counters),
        "repo_counters": {repo: dict(counter) for repo, counter in sorted(repo_counters.items())},
        "test_rule_counts": dict(rule_counters.most_common()),
        "test_kind_counts": dict(kind_counters.most_common()),
        "test_layer_counts": dict(layer_counters.most_common()),
        "elapsed_sec": round(time.time() - started, 3),
        "finished_at": now_iso(),
        "outputs": {
            "raw": str(raw_out),
            "dropped": str(dropped_out),
            "errors": str(errors_out),
            "summary": str(summary_out),
        },
    }
    summary_out.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
