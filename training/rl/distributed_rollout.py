"""Check native session placement once, then keep the standard Miles sampler."""
import asyncio
import collections
import concurrent.futures
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
import urllib.request

from miles.rollout.inference_rollout.inference_rollout_common import InferenceRolloutFn

def _expected_ips() -> set[str]:
    raw = os.getenv("ORIGENT_ROLLOUT_IPS", "").strip()
    return {ip.strip() for ip in raw.split(",") if ip.strip()}


def verify(args):
    assert not os.getenv("MILES_ROUTER_EXTERNAL_HOST")
    assert args.use_rollout_routing_replay and args.use_routing_replay
    addrs = args.session_server_addrs
    assert len(addrs) == len(set(addrs)) and len(addrs) > 0
    counts = collections.Counter(urlsplit("http://" + addr).hostname for addr in addrs)
    expected_ips = _expected_ips()
    if expected_ips:
        per_node = int(os.getenv("ORIGENT_SESSIONS_PER_NODE", "8"))
        assert dict(counts) == {ip: per_node for ip in expected_ips}, dict(counts)

    def health(addr):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://" + addr + "/health", timeout=10) as response:
            assert response.status == 200
        return addr

    with concurrent.futures.ThreadPoolExecutor(min(8, len(addrs))) as pool:
        checked = list(pool.map(health, addrs))
    report = dict(layout=dict(counts), addresses=checked, r3=True)
    (Path(args.save).parent / "session-layout-verified.json").write_text(json.dumps(report, indent=2) + "\n")
    print("DISTRIBUTED_SESSION_LAYOUT " + json.dumps(report), flush=True)


class CheckedDistributedRollout(InferenceRolloutFn):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._verified = False

    async def __call__(self, input):
        if not input.evaluation and not self._verified:
            await asyncio.to_thread(verify, self.constructor_input.args)
            self._verified = True
        return await super().__call__(input)
