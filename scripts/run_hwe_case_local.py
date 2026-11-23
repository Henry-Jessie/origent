#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


DEFAULT_PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONTAINER_CPUS = 8
CONTAINER_MEMORY = "64g"
CONTAINER_PIDS = 2048
STAGES = (
    ("base_test", "test.sh", False, "fail"),
    ("base_regression", "regression.sh", False, "pass"),
    ("gold_test", "test.sh", True, "pass"),
    ("gold_regression", "regression.sh", True, "pass"),
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build one prepared HWE image and run the four stages in fresh local Docker containers.",
    )
    parser.add_argument("--project-root", type=Path, default=DEFAULT_PROJECT_ROOT)
    parser.add_argument("--artifact-dir", required=True, type=Path)
    parser.add_argument("--template", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--base-commit", required=True)
    parser.add_argument("--image-name", required=True)
    parser.add_argument("--build-context-dir", required=True, type=Path)
    parser.add_argument("--base-test-signature", required=True)
    parser.add_argument("--gold-test-signature", required=True)
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--build-timeout", type=int, default=1800)
    parser.add_argument("--stage-timeout", type=int, default=1200)
    return parser.parse_args()


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def run_logged(
    cmd: str | list[str],
    *,
    log_path: Path,
    cwd: Path,
    timeout: int,
) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            text=True,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
    return proc.returncode


def render_context(args: argparse.Namespace, prepare_script: Path, log_path: Path) -> dict[str, Any]:
    if args.build_context_dir.exists():
        shutil.rmtree(args.build_context_dir)
    args.build_context_dir.parent.mkdir(parents=True, exist_ok=True)
    metadata_path = args.build_context_dir / "meta.json"
    cmd = [
        sys.executable,
        str(args.project_root / "scripts/render_repo_template.py"),
        "--template",
        args.template,
        "--profile",
        args.profile,
        "--base-commit",
        args.base_commit,
        "--prepare-script",
        str(prepare_script),
        "--image-name",
        args.image_name,
        "--output-dir",
        str(args.build_context_dir),
        "--metadata-json",
        str(metadata_path),
    ]
    returncode = run_logged(cmd, log_path=log_path, cwd=args.project_root, timeout=120)
    if returncode != 0:
        raise RuntimeError(f"prepared context render exited {returncode}")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    expected = {
        "profile": args.profile,
        "image_kind": "image_default",
        "image_name": args.image_name,
        "base_commit": args.base_commit,
        "has_prepare_script": True,
    }
    mismatches = [key for key, value in expected.items() if metadata.get(key) != value]
    if mismatches:
        raise ValueError("render metadata mismatch: " + ",".join(mismatches))
    return metadata


def stage_command(
    with_gold: bool,
    script_name: str,
    capture_prepared_head: bool,
) -> str:
    prefix = (
        "git rev-parse --verify 'HEAD^{commit}' > /tmp/hwe-prepared-head; "
        if capture_prepared_head
        else ""
    )
    if with_gold:
        return (
            "set -euo pipefail; "
            f"{prefix}"
            "git apply --check /tmp/gold.patch; "
            "git apply /tmp/gold.patch; "
            f"bash /tmp/{script_name}"
        )
    return f"set -euo pipefail; {prefix}bash /tmp/{script_name}"


def run_stage(
    args: argparse.Namespace,
    *,
    workdir: str,
    name: str,
    script_name: str,
    with_gold: bool,
    expected: str,
    signature: str | None,
    log_path: Path,
    prepared_head_path: Path | None = None,
) -> dict[str, Any]:
    script_path = args.artifact_dir / script_name
    container_key = hashlib.sha256(
        f"{args.artifact_dir}\0{args.image_name}".encode()
    ).hexdigest()[:12]
    container_name = f"hwe-{container_key}-{os.getpid()}-{name}"
    command = [
        "docker",
        "run",
        "--rm",
        "--name",
        container_name,
        "--label",
        f"io.hwe-bench.run-id={args.run_id}",
        "--label",
        f"io.hwe-bench.case-id={args.artifact_dir.name}",
        "--network",
        "host",
        "--cpus",
        str(CONTAINER_CPUS),
        "--memory",
        CONTAINER_MEMORY,
        "--pids-limit",
        str(CONTAINER_PIDS),
        "--interactive=false",
        "--workdir",
        workdir,
        "--volume",
        f"{script_path}:/tmp/{script_name}:ro",
    ]
    if with_gold:
        command.extend(
            [
                "--volume",
                f"{args.artifact_dir / 'gold.patch'}:/tmp/gold.patch:ro",
            ]
        )
    if prepared_head_path is not None:
        prepared_head_path.touch()
        prepared_head_path.chmod(0o666)
        command.extend(
            ["--volume", f"{prepared_head_path}:/tmp/hwe-prepared-head"]
        )
    command_path = log_path.with_suffix(".command")
    if command_path.exists():
        command_path.chmod(0o644)
    command_path.write_text(
        stage_command(
            with_gold,
            script_name,
            prepared_head_path is not None,
        ) + "\n",
        encoding="utf-8",
    )
    command_path.chmod(0o444)
    command.extend(["--volume", f"{command_path}:/tmp/hwe-stage-command:ro"])
    command.extend(
        [
            args.image_name,
            "bash",
            "/tmp/hwe-stage-command",
        ]
    )

    try:
        cmd = command
        returncode = run_logged(
            cmd,
            log_path=log_path,
            cwd=args.project_root,
            timeout=args.stage_timeout,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(
            ["docker", "rm", "--force", container_name],
            cwd=args.project_root,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {
            "name": name,
            "expected": expected,
            "result": "timeout",
            "returncode": None,
            "signature": signature,
            "signature_found": False,
            "passed": False,
            "container_name": container_name,
            "log": str(log_path),
        }

    output = log_path.read_text(encoding="utf-8", errors="replace")
    signature_found = signature in output if signature else False
    if expected == "fail":
        passed = returncode != 0 and signature_found
        result = "fail" if passed else ("pass" if returncode == 0 else "error")
    else:
        passed = returncode == 0 and (signature is None or signature_found)
        result = "pass" if passed else "error"
    return {
        "name": name,
        "expected": expected,
        "result": result,
        "returncode": returncode,
        "signature": signature,
        "signature_found": signature_found,
        "passed": passed,
        "container_name": container_name,
        "log": str(log_path),
    }


def main() -> int:
    args = parse_args()
    configured_build_timeout = os.environ.get("HWE_CASE_BUILD_TIMEOUT")
    if configured_build_timeout:
        args.build_timeout = int(configured_build_timeout)
    args.project_root = args.project_root.resolve()
    args.artifact_dir = args.artifact_dir.resolve()
    args.build_context_dir = args.build_context_dir.resolve()
    args.run_id = os.environ.get("HWE_RUN_ID") or hashlib.sha256(
        str(args.artifact_dir.parent).encode()
    ).hexdigest()[:10]
    output_json = (
        args.output_json.resolve()
        if args.output_json
        else args.artifact_dir / "logs" / "local_execution.json"
    )
    logs_dir = output_json.parent
    logs_dir.mkdir(parents=True, exist_ok=True)
    prepare_script = args.artifact_dir / "prepare_script.sh"
    for name in ("prepare_script.sh", "test.sh", "regression.sh", "gold.patch"):
        if not (args.artifact_dir / name).is_file():
            raise FileNotFoundError(args.artifact_dir / name)

    base_output = {
        "accepted": False,
        "prepared_runtime": "local_docker",
        "profile": args.profile,
        "base_commit": args.base_commit,
        "image_name": args.image_name,
        "run_id": args.run_id,
        "context_dir": str(args.build_context_dir),
        "container_resources": {
            "cpus": CONTAINER_CPUS,
            "memory": CONTAINER_MEMORY,
            "pids": CONTAINER_PIDS,
            "network": "host",
        },
    }
    render_log = logs_dir / "render.log"
    build_log = logs_dir / "prepare.log"
    logs = {
        "prepare": str(build_log),
        **{name: str(logs_dir / f"{name}.log") for name, _, _, _ in STAGES},
    }

    try:
        metadata = render_context(args, prepare_script, render_log)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        output = {
            **base_output,
            "prepare_result": "not_run",
            "metadata": None,
            "stages": [],
            "logs": logs,
            "failure": {
                "stage": "prepared_image_render",
                "reason": f"{type(exc).__name__}: {exc}",
            },
        }
        write_json(output_json, output)
        print(json.dumps(output, ensure_ascii=False, sort_keys=True))
        return 1

    build_cmd = [
        "docker",
        "build",
        "--network",
        "host",
        "--label",
        f"io.hwe-bench.run-id={args.run_id}",
        "--label",
        f"io.hwe-bench.case-id={args.artifact_dir.name}",
        "--ulimit",
        f"nproc={CONTAINER_PIDS}:{CONTAINER_PIDS}",
        "--tag",
        args.image_name,
        str(args.build_context_dir),
    ]
    try:
        build_returncode = run_logged(
            build_cmd,
            log_path=build_log,
            cwd=args.project_root,
            timeout=args.build_timeout,
        )
    except subprocess.TimeoutExpired:
        output = {
            **base_output,
            "prepare_result": "timeout",
            "metadata": metadata,
            "workdir": metadata["workdir"],
            "stages": [],
            "logs": logs,
            "failure": {
                "stage": "prepared_image_build",
                "reason": f"docker build exceeded {args.build_timeout} seconds",
            },
        }
        write_json(output_json, output)
        print(json.dumps(output, ensure_ascii=False, sort_keys=True))
        return 1
    if build_returncode != 0:
        output = {
            **base_output,
            "prepare_result": "error",
            "metadata": metadata,
            "workdir": metadata["workdir"],
            "stages": [],
            "logs": logs,
            "failure": {
                "stage": "prepared_image_build",
                "reason": f"docker build exited {build_returncode}; see {build_log}",
            },
        }
        write_json(output_json, output)
        print(json.dumps(output, ensure_ascii=False, sort_keys=True))
        return 1

    signatures = {
        "base_test": args.base_test_signature,
        "gold_test": args.gold_test_signature,
    }
    prepared_head_path = args.artifact_dir / "prepared_head.txt"
    stages = [
        run_stage(
            args,
            workdir=str(metadata["workdir"]),
            name=name,
            script_name=script_name,
            with_gold=with_gold,
            expected=expected,
            signature=signatures.get(name),
            log_path=logs_dir / f"{name}.log",
            prepared_head_path=prepared_head_path if name == "base_test" else None,
        )
        for name, script_name, with_gold, expected in STAGES
    ]
    accepted = all(stage["passed"] for stage in stages)
    prepared_head = prepared_head_path.read_text(encoding="utf-8").strip()
    prepared_head_path.unlink(missing_ok=True)
    if accepted and not prepared_head:
        raise RuntimeError("accepted execution did not capture prepared HEAD")
    output = {
        **base_output,
        "accepted": accepted,
        "prepare_result": "pass",
        "metadata": metadata,
        "workdir": metadata["workdir"],
        "prepared_head": prepared_head or None,
        "stages": stages,
        "logs": logs,
        "failure": None
        if accepted
        else {
            "stage": next(stage["name"] for stage in stages if not stage["passed"]),
            "reason": "four-stage result or signature mismatch",
        },
    }
    write_json(output_json, output)
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
