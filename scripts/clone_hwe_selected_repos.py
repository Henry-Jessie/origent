#!/usr/bin/env python3
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Clone selected HWE repositories.")
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--repo-root", required=True, type=Path)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument(
        "--proxy",
        default="",
        help="Optional HTTP/HTTPS proxy URL for git clone (defaults to inheriting host env).",
    )
    return parser.parse_args()


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def clone_one(
    repo: str,
    repo_root: Path,
    run_dir: Path,
    attempts: int,
    proxy: str,
) -> dict[str, object]:
    slug = repo.replace("/", "__")
    destination = repo_root / slug
    log_path = run_dir / "logs" / f"{slug}.log"
    started_at = now()
    started = time.monotonic()

    if (destination / ".git").is_dir():
        return {
            "repo": repo,
            "destination": str(destination),
            "status": "existing",
            "attempts": 0,
            "started_at": started_at,
            "finished_at": now(),
            "duration_sec": round(time.monotonic() - started, 3),
            "log": str(log_path),
        }
    if destination.exists():
        raise RuntimeError(f"destination exists but is not a Git repository: {destination}")

    environment = os.environ.copy()
    if proxy:
        environment.update(
            {
                "HTTP_PROXY": proxy,
                "HTTPS_PROXY": proxy,
                "http_proxy": proxy,
                "https_proxy": proxy,
            }
        )
    environment.update(
        {
            "GIT_LFS_SKIP_SMUDGE": "1",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    command = [
        "git",
        "clone",
        f"https://github.com/{repo}.git",
        str(destination),
    ]
    return_code = 1
    with log_path.open("w", encoding="utf-8") as log:
        for attempt in range(1, attempts + 1):
            log.write(f"[{now()}] attempt={attempt} command={' '.join(command)}\n")
            log.flush()
            process = subprocess.run(
                command,
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                text=True,
            )
            return_code = process.returncode
            if return_code == 0:
                break
            log.write(f"[{now()}] attempt={attempt} exit={return_code}\n")
            log.flush()
            if destination.exists():
                subprocess.run(
                    ["rm", "-rf", "--", str(destination)],
                    check=True,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
            if attempt < attempts:
                time.sleep(10 * attempt)

    status = "success" if return_code == 0 else "failed"
    result: dict[str, object] = {
        "repo": repo,
        "destination": str(destination),
        "status": status,
        "attempts": attempt,
        "return_code": return_code,
        "started_at": started_at,
        "finished_at": now(),
        "duration_sec": round(time.monotonic() - started, 3),
        "log": str(log_path),
    }
    if status == "success":
        head = subprocess.run(
            ["git", "-C", str(destination), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        commit_count = subprocess.run(
            ["git", "-C", str(destination), "rev-list", "--all", "--count"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        result["head"] = head
        result["commit_count"] = int(commit_count)
    return result


def main() -> int:
    args = parse_args()
    args.repo_root.mkdir(parents=True, exist_ok=True)
    (args.run_dir / "logs").mkdir(parents=True, exist_ok=True)
    (args.run_dir / "status").mkdir(parents=True, exist_ok=True)

    with args.manifest.open(newline="", encoding="utf-8") as source:
        repos = [row["repo"] for row in csv.DictReader(source)]

    results: list[dict[str, object]] = []
    started_at = now()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        future_to_repo = {
            executor.submit(
                clone_one,
                repo,
                args.repo_root,
                args.run_dir,
                args.attempts,
                args.proxy,
            ): repo
            for repo in repos
        }
        for future in concurrent.futures.as_completed(future_to_repo):
            repo = future_to_repo[future]
            try:
                result = future.result()
            except Exception as error:
                result = {
                    "repo": repo,
                    "status": "failed",
                    "finished_at": now(),
                    "error": f"{type(error).__name__}: {error}",
                }
            results.append(result)
            write_json(
                args.run_dir / "status" / f"{repo.replace('/', '__')}.json",
                result,
            )
            success = sum(
                item["status"] in {"success", "existing"} for item in results
            )
            failed = sum(item["status"] == "failed" for item in results)
            write_json(
                args.run_dir / "progress.json",
                {
                    "started_at": started_at,
                    "updated_at": now(),
                    "total": len(repos),
                    "completed": len(results),
                    "success": success,
                    "failed": failed,
                    "workers": args.workers,
                },
            )

    results.sort(key=lambda item: str(item["repo"]).lower())
    with (args.run_dir / "results.jsonl").open("w", encoding="utf-8") as output:
        for result in results:
            output.write(json.dumps(result, ensure_ascii=False) + "\n")
    failed = [item for item in results if item["status"] == "failed"]
    write_json(
        args.run_dir / "summary.json",
        {
            "started_at": started_at,
            "finished_at": now(),
            "manifest": str(args.manifest),
            "repo_root": str(args.repo_root),
            "total": len(repos),
            "success": len(results) - len(failed),
            "failed": len(failed),
            "failed_repositories": [item["repo"] for item in failed],
            "workers": args.workers,
        },
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
