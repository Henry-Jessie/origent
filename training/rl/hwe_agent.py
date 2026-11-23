"""
Custom agent function for ``agentic_tool_call.generate``.

Dispatches to a Harbor-based agent server and returns env metadata
as a plain dict. The generate layer merges this into sample.metadata so
downstream reward models (--custom-rm-path) can extract reward, eval
reports, etc.

Task-type agnostic — the server + Harbor task directory handle all
differentiation (environment, grading harness, agent selection).
"""

import asyncio
import hashlib
import json
import logging
import os
import socket
from typing import Any
from urllib.parse import urlsplit

import httpx
from miles.rollout.agentic.session import resolve_session_url
from miles.utils.http_utils import post

logger = logging.getLogger(__name__)

# Backstop for an unreachable agent server; its own --agent-timeout should fire first.
_DEFAULT_AGENT_TRIAL_TIMEOUT_S = 7200

_agent_server_client: httpx.AsyncClient | None = None


def _agent_trial_timeout_s() -> int:
    """Per-trial ceiling for the agent-server call, overridable via AGENT_TRIAL_TIMEOUT."""
    return int(os.environ.get("AGENT_TRIAL_TIMEOUT", _DEFAULT_AGENT_TRIAL_TIMEOUT_S))


def _get_agent_server_client() -> httpx.AsyncClient:
    """Return a client whose long-running requests survive idle network paths."""
    global _agent_server_client
    if _agent_server_client is None:
        socket_options = [
            (socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1),
            (socket.IPPROTO_TCP, getattr(socket, "TCP_KEEPIDLE", 4), 60),
            (socket.IPPROTO_TCP, getattr(socket, "TCP_KEEPINTVL", 5), 30),
            (socket.IPPROTO_TCP, getattr(socket, "TCP_KEEPCNT", 6), 5),
        ]
        transport = httpx.AsyncHTTPTransport(
            socket_options=socket_options,
            limits=httpx.Limits(max_connections=256, max_keepalive_connections=32),
        )
        _agent_server_client = httpx.AsyncClient(
            transport=transport,
            timeout=None,
        )
    return _agent_server_client


def _agent_server_urls() -> list[str]:
    urls = [url.strip().rstrip("/") for url in os.environ.get("AGENT_SERVER_URLS", "").split(",") if url.strip()]
    if not urls:
        raise ValueError("AGENT_SERVER_URLS must name at least one CPU agent server")
    return urls


def _all_agent_server_urls() -> list[str]:
    urls = [url.strip().rstrip("/") for url in os.environ.get("AGENT_SERVER_URLS", "").split(",") if url.strip()]
    if raw_by_node := os.environ.get("AGENT_SERVER_URLS_BY_NODE"):
        urls.extend(str(u).strip().rstrip("/") for u in json.loads(raw_by_node).values() if str(u).strip())
    deduped = list(dict.fromkeys(urls))
    if not deduped:
        raise ValueError("Set AGENT_SERVER_URLS or AGENT_SERVER_URLS_BY_NODE")
    return deduped


def _select_agent_server_url(session_base_url: str, metadata: dict[str, Any]) -> str:
    sandbox_node = str(metadata.get("sandbox_node", ""))
    if sandbox_node:
        return str(json.loads(os.environ["AGENT_SERVER_URLS_BY_NODE"])[sandbox_node]).rstrip("/")
    urls = _agent_server_urls()
    digest = hashlib.sha256(session_base_url.encode()).digest()
    return urls[int.from_bytes(digest[:8], "big") % len(urls)]


async def _post_agent_server(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    client = _get_agent_server_client()
    response = await client.post(url, json=payload)
    response.raise_for_status()
    return response.json()


async def run(
    base_url: str,
    prompt: Any,
    request_kwargs: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    **kwargs,
) -> dict[str, Any] | None:
    """Run a single task instance via the Harbor agent server."""
    metadata = metadata or {}
    request_kwargs = request_kwargs or {}

    agent_server_url = _select_agent_server_url(base_url, metadata)
    model_name = os.getenv(
        "AGENT_MODEL_NAME",
        os.getenv("SWE_AGENT_MODEL_NAME", "model"),
    )

    session_url = resolve_session_url(base_url)
    external_host = os.getenv("MILES_ROUTER_EXTERNAL_HOST")

    request: dict[str, Any] = {
        **metadata,
        "base_url": session_url,
        "model": f"{os.getenv('AGENT_MODEL_PROVIDER', 'miles')}/{model_name}",
        "sampling_params": request_kwargs,
    }

    max_seq_len = metadata.get("max_seq_len")
    if max_seq_len is not None:
        request["max_seq_len"] = int(max_seq_len)

    session_server_id = metadata.get("session_server_id")
    if session_server_id is not None:
        if external_host:
            port = urlsplit(f"http://{session_server_id}").port
            session_server_id = f"{external_host}:{port}"
        request["session_server_id"] = session_server_id

    session_server_instance_id = metadata.get("session_server_instance_id")
    if session_server_instance_id is not None:
        request["session_server_instance_id"] = session_server_instance_id

    trial_timeout_s = _agent_trial_timeout_s()
    try:
        response = await asyncio.wait_for(
            _post_agent_server(f"{agent_server_url}/run", request),
            timeout=trial_timeout_s,
        )
    except asyncio.TimeoutError:
        logger.error(f"Agent server call timed out after {trial_timeout_s}s")
        return None
    except asyncio.CancelledError:
        logger.warning("Agent server call cancelled (sibling task failure?)")
        return None
    except httpx.HTTPError as e:
        logger.error(f"Agent server call failed: {e}")
        return None

    return {
        "reward": response["reward"],
        "exit_status": response.get("exit_status", ""),
        "eval_report": response.get("eval_report", {}),
        "agent_metrics": response.get("agent_metrics", {}),
    }


async def abort(args) -> None:
    """Flush only this run's session instances from the eight CPU servers."""
    instance_ids = set((getattr(args, "session_server_instance_ids", None) or {}).values())
    singular = getattr(args, "session_server_instance_id", None)
    if singular:
        instance_ids.add(singular)
    if not instance_ids:
        return

    admin_secret = os.getenv("HARBOR_ADMIN_SECRET")
    headers = {"Authorization": f"Bearer {admin_secret}"} if admin_secret else None

    async def flush(url, instance_id):
        result = await post(
            f"{url}/flush", {"session_server_instance_id": instance_id},
            max_retries=3, headers=headers,
        )
        logger.info("Flushed agent server %s: %s", url, result)

    await asyncio.gather(*(flush(url, instance_id)
                           for url in _all_agent_server_urls() for instance_id in instance_ids))
