#!/usr/bin/env python3
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import os
import re
import shutil
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Any

from hwe_run_paths import repository_dir

DEFAULT_PROJECT_ROOT = Path(__file__).resolve().parents[1]
SELECTION_DIR = Path("inputs/selections")
DEFAULT_INPUT = SELECTION_DIR / "candidates.jsonl"
DEFAULT_MANIFEST = SELECTION_DIR / "selected_repositories.csv"
DEFAULT_PROMPT = Path("prompts/profile_generation/generate_repo_profile.md")
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run isolated Codex workers for HWE repository profiles.",
    )
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--project-root", type=Path, default=DEFAULT_PROJECT_ROOT)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--prompt-template", type=Path, default=DEFAULT_PROMPT)
    parser.add_argument("--codex-home", type=Path, required=True)
    parser.add_argument("--codex-bin", default="codex")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--repo", action="append")
    selection.add_argument("--all", action="store_true")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--timeout-sec", type=int, default=21600)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def project_path(project_root: Path, path: Path) -> Path:
    return path if path.is_absolute() else project_root / path


def python_name(value: str) -> str:
    name = re.sub(r"[^a-z0-9_]+", "_", value.lower()).strip("_")
    if not name:
        raise ValueError(f"cannot derive Python name from {value!r}")
    if name[0].isdigit():
        name = "repo_" + name
    return name


def load_manifest(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as source:
        repos = [row["repo"].strip() for row in csv.DictReader(source)]
    if len(repos) != len(set(repos)):
        raise ValueError(f"duplicate repositories in {path}")
    return repos


def derive_repo_slugs(repos: list[str]) -> dict[str, str]:
    result = {
        repo: python_name(repo.rsplit("/", 1)[-1])
        for repo in repos
    }
    counts = Counter(result.values())
    collisions = sorted(slug for slug, count in counts.items() if count > 1)
    if collisions:
        raise ValueError(f"repository slug collisions: {collisions}")
    return result


def materialize_candidates(
    input_path: Path,
    repos: list[str],
    output_dir: Path,
) -> tuple[dict[str, Path], dict[str, Counter[str]], dict[str, int]]:
    candidates_dir = output_dir / "candidates"
    candidates_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        repo: candidates_dir / f"{repo.replace('/', '__')}.jsonl"
        for repo in repos
    }
    temporary = {repo: path.with_suffix(".jsonl.tmp") for repo, path in paths.items()}
    handles = {
        repo: path.open("w", encoding="utf-8")
        for repo, path in temporary.items()
    }
    languages = {repo: Counter() for repo in repos}
    counts = Counter()
    try:
        with input_path.open("r", encoding="utf-8") as source:
            for line in source:
                row = json.loads(line)
                repo = row["repo"]
                if repo not in handles:
                    continue
                handles[repo].write(line)
                counts[repo] += 1
                language = row["seed_language"]
                languages[repo][language] += 1
    finally:
        for handle in handles.values():
            handle.close()
    missing = [repo for repo in repos if counts[repo] == 0]
    if missing:
        raise ValueError(f"repositories missing from candidate input: {missing}")
    for repo in repos:
        temporary[repo].replace(paths[repo])
    return paths, languages, dict(counts)


def language_dir(counter: Counter[str]) -> str:
    language, _ = counter.most_common(1)[0]
    return "cpp" if language == "C++" else python_name(language)


def render_prompt(template: str, values: dict[str, str]) -> str:
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace("{{" + key + "}}", value)
    leftovers = sorted(set(re.findall(r"\{\{([A-Z_]+)\}\}", rendered)))
    if leftovers:
        raise ValueError(f"unresolved prompt placeholders: {leftovers}")
    return rendered


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def run_worker(
    task: dict[str, Any],
    args: argparse.Namespace,
    env: dict[str, str],
) -> dict[str, Any]:
    repo = task["repo"]
    stem = repo.replace("/", "__")
    prompt_path = args.output_dir / "prompts" / f"{stem}.md"
    log_path = args.output_dir / "codex_logs" / f"{stem}.jsonl"
    stderr_path = args.output_dir / "codex_logs" / f"{stem}.stderr.log"
    last_path = args.output_dir / "last_messages" / f"{stem}.txt"
    prompt_path.write_text(task["prompt"], encoding="utf-8")
    write_json(args.output_dir / "tasks" / f"{stem}.json", task["metadata"])

    if args.dry_run:
        return {
            "repo": repo,
            "status": "dry_run",
            "codex_exit": 0,
            "prompt_path": str(prompt_path),
            "profile_run_root": task["metadata"]["profile_run_root"],
            "duration_sec": 0.0,
        }

    command = [
        args.codex_bin,
        "exec",
        "--json",
        "--strict-config",
        "--skip-git-repo-check",
        "--cd",
        str(args.project_root),
        "--output-last-message",
        str(last_path),
        "-",
    ]
    started = time.time()
    with log_path.open("w", encoding="utf-8") as stdout, stderr_path.open(
        "w", encoding="utf-8"
    ) as stderr:
        try:
            process = subprocess.run(
                command,
                input=task["prompt"],
                text=True,
                cwd=args.project_root,
                env=env,
                stdout=stdout,
                stderr=stderr,
                timeout=args.timeout_sec,
            )
            return_code = process.returncode
            if return_code != 0:
                status = "failed"
                error = f"Codex exited with status {return_code}"
            else:
                status = "completed"
                error = ""
        except subprocess.TimeoutExpired:
            status = "timeout"
            return_code = 124
            error = f"worker exceeded {args.timeout_sec}s"
    return {
        "repo": repo,
        "status": status,
        "codex_exit": return_code,
        "error": error,
        "prompt_path": str(prompt_path),
        "log_path": str(log_path),
        "stderr_path": str(stderr_path),
        "last_message_path": str(last_path),
        "profile_run_root": task["metadata"]["profile_run_root"],
        "duration_sec": round(time.time() - started, 3),
    }


def main() -> int:
    args = parse_args()
    args.project_root = args.project_root.resolve()
    args.input = project_path(args.project_root, args.input).resolve()
    args.manifest = project_path(args.project_root, args.manifest).resolve()
    args.prompt_template = project_path(
        args.project_root, args.prompt_template
    ).resolve()
    args.codex_home = args.codex_home.resolve()
    args.output_dir = args.output_dir.resolve()
    if not args.dry_run and shutil.which(args.codex_bin) is None:
        raise RuntimeError(
            f"{args.codex_bin!r} is not on PATH; install Codex CLI or pass --codex-bin"
        )

    manifest_repos = load_manifest(args.manifest)
    requested = manifest_repos if args.all else list(dict.fromkeys(args.repo))
    unknown = sorted(set(requested) - set(manifest_repos))
    if unknown:
        raise ValueError(f"repositories not in selected manifest: {unknown}")

    for name in ("prompts", "codex_logs", "last_messages", "tasks"):
        (args.output_dir / name).mkdir(parents=True, exist_ok=True)
    candidate_paths, languages, counts = materialize_candidates(
        args.input, requested, args.output_dir
    )
    slugs = derive_repo_slugs(manifest_repos)
    prompt_template = args.prompt_template.read_text(encoding="utf-8")

    tasks = []
    for repo in requested:
        slug = slugs[repo]
        language = language_dir(languages[repo])
        clone_path = args.project_root / "repo" / repo.replace("/", "__")
        if not (clone_path / ".git").is_dir():
            raise FileNotFoundError(f"missing full clone: {clone_path}")
        template_path = args.project_root / "harness/repos" / language / f"{slug}.py"
        case_prompt_path = (
            args.project_root / "prompts/case_config" / f"{slug}_case_config_prompt.md"
        )
        profile_run_root = repository_dir(args.project_root / "profile_runs", repo) / "profile"
        metadata = {
            "repo": repo,
            "repo_slug": slug,
            "language_dir": language,
            "language_counts": dict(languages[repo]),
            "candidate_rows": counts[repo],
            "clone_path": str(clone_path),
            "candidate_jsonl": str(candidate_paths[repo]),
            "template_output_path": str(template_path),
            "case_prompt_output_path": str(case_prompt_path),
            "profile_run_root": str(profile_run_root),
            "codex_home": str(args.codex_home),
        }
        prompt = render_prompt(
            prompt_template,
            {
                "REPO": repo,
                "REPO_SLUG": slug,
                "LANGUAGE_DIR": language,
                "CLONE_PATH": str(clone_path),
                "CANDIDATE_JSONL": str(candidate_paths[repo]),
                "TEMPLATE_OUTPUT_PATH": str(template_path),
                "CASE_PROMPT_OUTPUT_PATH": str(case_prompt_path),
                "PROFILE_RUN_ROOT": str(profile_run_root),
                "CODEX_HOME": str(args.codex_home),
            },
        )
        tasks.append({"repo": repo, "metadata": metadata, "prompt": prompt})

    env = os.environ.copy()
    env["CODEX_HOME"] = str(args.codex_home)
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(run_worker, task, args, env) for task in tasks]
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            results.append(result)
            write_json(
                args.output_dir / "progress.json",
                {
                    "total": len(tasks),
                    "completed": len(results),
                    "counts": dict(Counter(row["status"] for row in results)),
                    "workers": args.workers,
                    "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                },
            )

    results.sort(key=lambda row: row["repo"].lower())
    with (args.output_dir / "results.jsonl").open("w", encoding="utf-8") as output:
        for result in results:
            output.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
    failed = [row for row in results if row["status"] in {"failed", "timeout"}]
    write_json(
        args.output_dir / "summary.json",
        {
            "total": len(results),
            "completed": len(results) - len(failed),
            "failed": len(failed),
            "repositories": [row["repo"] for row in results],
            "workers": args.workers,
            "dry_run": args.dry_run,
        },
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
