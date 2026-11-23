#!/usr/bin/env python3
"""Fixed-task Harbor evaluation against existing OpenAI-compatible model servers.

The optional shared model allocator uses Ray. Harbor execution and result
collection remain ordinary HTTP calls; each trajectory keeps one model endpoint.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
from contextlib import nullcontext
import fcntl
import hashlib
import http.client
import io
import json
import math
import os
from pathlib import Path
import queue
import socket
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse


def write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    with temporary.open("w") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def result_key(model: str, case_id: str, repeat_id: int) -> str:
    identity = json.dumps([model, case_id, repeat_id], ensure_ascii=False)
    return hashlib.sha256(identity.encode()).hexdigest()[:24]


def read_model_urls(path: Path) -> list[str]:
    urls = [entry["url"].rstrip("/") for entry in json.loads(path.read_text())["endpoints"]]
    if not urls or len(urls) != len(set(urls)):
        raise ValueError(f"Model endpoints must be nonempty and unique: {path}")
    for url in urls:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"Invalid model endpoint: {url!r}")
    return urls


def process_jobs(jobs, run_job, capacity: int, concurrency_file: Path | None) -> None:
    """Adjust new admissions without cancelling any already submitted trajectory."""
    target = None
    submitted = 0
    pending = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=capacity) as pool:
        while pending or not jobs.empty():
            limit = int(concurrency_file.read_text().strip()) if concurrency_file else capacity
            if not 0 <= limit <= capacity:
                raise ValueError(f'Concurrency must be between 0 and {capacity}: {limit}')
            if limit != target:
                target = limit
                print(json.dumps({'event': 'concurrency_changed', 'target': target,
                                  'active': len(pending), 'pending': jobs.qsize()}), flush=True)
            while len(pending) < target and not jobs.empty():
                pending.add(pool.submit(run_job, jobs.get_nowait(), submitted))
                submitted += 1
            if pending:
                finished, pending = concurrent.futures.wait(
                    pending, timeout=2, return_when=concurrent.futures.FIRST_COMPLETED)
                for future in finished:
                    future.result()
            else:
                time.sleep(2)


def post_trial(url: str, payload: dict, timeout: float) -> dict:
    parsed = urllib.parse.urlsplit(url)
    connection_type = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    connection = connection_type(parsed.hostname, parsed.port, timeout=min(timeout, 10))
    try:
        # Direct cluster connection, without inherited download proxies. Linux
        # keepalive prevents long tool/verifier waits from expiring idle TCP paths.
        connection.connect()
        connection.sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        if sys.platform == "linux":
            connection.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 60)
            connection.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 30)
            connection.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 5)
        connection.sock.settimeout(timeout)
        connection.request("POST", parsed.path.rstrip("/") + "/run", json.dumps(payload).encode(),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        body = response.read()
        if not 200 <= response.status < 300:
            raise urllib.error.HTTPError(url, response.status, response.reason, response.headers, io.BytesIO(body))
        return json.loads(body)
    finally:
        connection.close()


def interpret_response(response: dict) -> dict:
    """A missing verifier score is unscored, even if the legacy API says reward=0."""
    exit_status = response["exit_status"]
    error = response["error"]
    report = response["eval_report"]
    score = report.get("reward")
    if score is not None:
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise ValueError(f"Invalid verifier reward: {score!r}")
        if not math.isfinite(score) or score not in (0, 1):
            raise ValueError(f"HWE verifier reward must be 0 or 1: {score!r}")
        score = float(score)
    if error is None and exit_status != "Submitted":
        error = {"type": exit_status, "message": "Harbor trial did not finish normally"}
    if error is None and score is None:
        error = {"type": "MissingVerifierReward", "message": "No verifier reward was returned"}
    trial_dir = response["trial_dir"]
    if error is None and not trial_dir:
        error = {"type": "MissingTrialArtifacts", "message": "Harbor returned no trajectory directory"}
    return {
        "status": "error" if error else ("passed" if score == 1 else "failed"),
        "reward": score,
        "error": error,
        "trial_dir": trial_dir,
        "exit_status": exit_status,
        "server_response": response,
    }


def run(args: argparse.Namespace, *, balancer=None) -> dict:
    source = args.prompt_data.read_bytes()
    rows = [json.loads(line) for line in source.splitlines() if line.strip()]
    case_ids = [row["metadata"]["instance_id"] for row in rows]
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("Duplicate case IDs in evaluation data; use the original unpadded view")
    routes = json.loads(args.agent_servers_by_node)
    for row in rows:
        if str(row["metadata"]["sandbox_node"]) not in routes:
            raise ValueError(f"No Harbor endpoint for {row['metadata']['sandbox_node']}")
    urls = [url.strip().rstrip("/") for url in args.model_urls.split(",") if url.strip()]
    if args.model_urls_file is not None:
        urls = read_model_urls(args.model_urls_file)
    agent_config = json.loads(args.agent_config.read_text()) if args.agent_config else None
    api_key = args.api_key_file.read_text().strip() if args.api_key_file else "dummy"
    served_model = args.served_model
    context_length = args.context_length
    sampling = {"temperature": args.temperature, "top_p": args.top_p,
                "max_tokens": args.max_output_tokens}
    if agent_config is not None:
        served_model = agent_config["model_name"]
        provider, model = served_model.split("/", 1)
        opencode = agent_config["kwargs"]["opencode_config"]
        limits = opencode["provider"][provider]["models"][model]["limit"]
        context_length = limits["context"]
        # The complete profile owns sampling, just as in a native Harbor job.
        sampling = {"max_tokens": limits["output"]}
    if not urls or args.concurrency < 1 or args.repeats < 1 or args.repeat_start < 0:
        raise ValueError("Model URLs and positive concurrency/repeats are required")
    for url in urls + list(routes.values()):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"Invalid endpoint URL: {url!r}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    results_dir = args.output_dir / "results"
    results_dir.mkdir(exist_ok=True)
    contract = {
        "model": args.model,
        "served_model": served_model,
        "prompt_sha256": hashlib.sha256(source).hexdigest(),
        "context_length": context_length,
        "sampling": sampling,
    }
    if agent_config is not None:
        contract["agent_config"] = agent_config
    # One coordinator owns a run directory. Changing node addresses or worker
    # count on resume is fine; silently changing the evaluated model/data is not.
    with (args.output_dir / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        contract_path = args.output_dir / "run.json"
        if contract_path.exists():
            if json.loads(contract_path.read_text()) != contract:
                raise ValueError("Run directory belongs to different model/data/sampling parameters")
        else:
            write_json(contract_path, contract)

        owner = str(args.output_dir.resolve())
        if balancer is not None:
            cleared = balancer.clear_owner(owner)
            print(json.dumps({'event': 'balancer_connected', 'owner': owner,
                              'cleared_stale_tasks': cleared}), flush=True)

        jobs: queue.Queue = queue.Queue()
        planned = []
        states: collections.Counter = collections.Counter()
        for repeat_id in range(args.repeat_start, args.repeat_start + args.repeats):
            for row in rows:
                case_id = row["metadata"]["instance_id"]
                key = result_key(args.model, case_id, repeat_id)
                path = results_dir / f"{key}.json"
                planned.append(path)
                if path.exists():
                    previous = json.loads(path.read_text())
                    if previous["status"] == "running":
                        # A killed coordinator leaves an ambiguous in-flight request.
                        # Report it, without launching a duplicate remote trial.
                        previous.update(status="error", reward=None, finished_at=time.time(),
                                        error={"type": "Interrupted", "message": "Previous coordinator exited before collecting this trial"})
                        write_json(path, previous)
                    states[previous["status"]] += 1
                else:
                    jobs.put((row, repeat_id, path))

        print(json.dumps({"event": "start", "tasks": len(planned), "pending": jobs.qsize(),
                          "saved": dict(states), "concurrency": args.concurrency}), flush=True)
        print_lock = threading.Lock()

        def evaluate_one(row, repeat_id, path, model_url):
            metadata = row["metadata"]
            agent_url = routes[str(metadata["sandbox_node"])]
            record = {
                "model": args.model, "case_id": metadata["instance_id"],
                "repeat_id": repeat_id, "status": "running", "reward": None,
                "error": None, "trial_dir": None, "started_at": time.time(),
                "model_url": model_url, "agent_url": agent_url,
                "task_metadata": metadata,
            }
            write_json(path, record)
            payload = {
                **metadata,
                "agent_name": "opencode", "base_url": model_url,
                "model": served_model, "max_seq_len": context_length,
                "sampling_params": contract["sampling"],
                "api_key": api_key,
                "evaluation_id": path.stem,
            }
            if agent_config is not None:
                payload["agent_config"] = agent_config
            try:
                response = post_trial(agent_url, payload, args.trial_timeout)
                record["server_response"] = response
                record.update(interpret_response(response))
            except (OSError, http.client.HTTPException,
                    ValueError, KeyError, TypeError) as exc:
                record.update(status="error", error={"type": type(exc).__name__,
                              "message": str(exc), "traceback": traceback.format_exc()})
                if isinstance(exc, urllib.error.HTTPError):
                    record["error"]["http_status"] = exc.code
                    record["error"]["response_body"] = exc.read().decode(errors="replace")
            record["finished_at"] = time.time()
            # Persist outside the request exception handler: a write failure
            # must surface as a coordinator error, not a failed model task.
            write_json(path, record)
            with print_lock:
                states[record["status"]] += 1
                print(json.dumps({"event": "finished", "case_id": record["case_id"],
                                  "repeat_id": repeat_id, "status": record["status"],
                                  "reward": record["reward"], "error": record["error"],
                                  "done": sum(states.values()), "total": len(planned)},
                                 ensure_ascii=False), flush=True)

        def run_job(job, index):
            row, repeat_id, path = job
            active_urls = read_model_urls(args.model_urls_file) if args.model_urls_file is not None else urls
            model_url = active_urls[index % len(active_urls)]
            reservation = balancer.claim(path.stem, owner) if balancer is not None else nullcontext(model_url)
            with reservation as selected_url:
                evaluate_one(row, repeat_id, path, selected_url)

        process_jobs(jobs, run_job, args.concurrency, args.concurrency_file)
        summary = {
            "model": args.model, "tasks": len(planned), "states": dict(states),
            "repeat_start": args.repeat_start, "repeats": args.repeats,
            "finished_at": time.time(),
        }
        write_json(args.output_dir / "summary.json", summary)
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt-data", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--model", required=True, help="Model identity stored in evaluation results")
    parser.add_argument("--served-model", default="miles/model")
    parser.add_argument("--model-urls", default="", help="Comma-separated complete API base URLs, including /v1 (optional if --model-urls-file is set)")
    parser.add_argument("--model-urls-file", type=Path,
                        help="Reload this endpoint manifest before each new trajectory")
    parser.add_argument("--model-balancer", help="Name of the shared trajectory allocator")
    parser.add_argument("--ray-address", help="Ray Client address for the allocator")
    parser.add_argument("--agent-config", type=Path, help="Harbor agent profile with model_name, env and kwargs")
    parser.add_argument("--api-key-file", type=Path, help="Read the API key without writing it into run artifacts")
    parser.add_argument("--agent-servers-by-node", required=True, help="JSON mapping sandbox_node to Harbor origin")
    parser.add_argument("--concurrency", type=int, required=True,
                        help="Worker capacity; fixed concurrency if no control file is supplied")
    parser.add_argument("--concurrency-file", type=Path,
                        help="Reload target concurrency every two seconds; 0 pauses new dispatch")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--repeat-start", type=int, default=0)
    parser.add_argument("--context-length", type=int, default=262144)
    parser.add_argument("--max-output-tokens", type=int, default=65536)
    parser.add_argument("--temperature", type=float, default=1.0)
    parser.add_argument("--top-p", type=float, default=1.0)
    parser.add_argument("--trial-timeout", type=float, default=25200)
    args = parser.parse_args()
    balancer = None
    if args.model_balancer:
        if not args.ray_address:
            parser.error('--model-balancer requires --ray-address')
        from hwe_eval_balancer import BalancerClient
        balancer = BalancerClient(args.ray_address, args.model_balancer)
    summary = run(args, balancer=balancer)
    raise SystemExit(1 if summary["states"].get("error", 0) else 0)


if __name__ == "__main__":
    main()
