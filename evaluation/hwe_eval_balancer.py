"""One shared, serial trajectory allocator for the existing Ray cluster."""
import argparse
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path

from run_hwe_eval import read_model_urls


class ModelBalancer:
    def __init__(self, endpoints_file):
        self.endpoints_file = Path(endpoints_file)
        self.active = {}

    def acquire(self, task_id, owner):
        if task_id in self.active:
            previous_owner, url = self.active[task_id]
            assert previous_owner == owner, 'Task already belongs to another coordinator'
            return url
        urls = read_model_urls(self.endpoints_file)
        counts = Counter(url for _, url in self.active.values())
        url = min(urls, key=lambda candidate: counts[candidate])
        self.active[task_id] = (owner, url)
        return url

    def release(self, task_id):
        self.active.pop(task_id)

    def clear_owner(self, owner):
        stale = [key for key, value in self.active.items() if value[0] == owner]
        for key in stale:
            del self.active[key]
        return len(stale)

    def snapshot(self):
        counts = Counter(url for _, url in self.active.values())
        return {'total': len(self.active),
                'endpoints': {url: counts[url] for url in read_model_urls(self.endpoints_file)},
                'owners': dict(Counter(owner for owner, _ in self.active.values()))}


class BalancerClient:
    def __init__(self, address, name):
        import ray
        ray.init(address=address, namespace='hwe-image-screen', log_to_driver=False)
        self.ray = ray
        self.actor = ray.get_actor(name)

    def clear_owner(self, owner):
        return self.ray.get(self.actor.clear_owner.remote(owner=owner), timeout=15)

    @contextmanager
    def claim(self, task_id, owner):
        url = self.ray.get(self.actor.acquire.remote(task_id=task_id, owner=owner), timeout=15)
        try:
            yield url
        finally:
            self.ray.get(self.actor.release.remote(task_id=task_id), timeout=15)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('start', 'status'))
    parser.add_argument('--address', required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--endpoints-file', type=Path, required=True)
    args = parser.parse_args()
    import ray
    ray.init(address=args.address, namespace='hwe-image-screen')
    if args.action == 'start':
        actor = ray.remote(num_cpus=0.1, num_gpus=0, max_concurrency=1)(ModelBalancer).options(
            name=args.name, lifetime='detached',
            runtime_env={'env_vars': {'PYTHONPATH': str(Path(__file__).resolve().parent)}}
        ).remote(str(args.endpoints_file))
    else:
        actor = ray.get_actor(args.name)
    print(json.dumps(ray.get(actor.snapshot.remote(), timeout=30)), flush=True)
    ray.shutdown()


if __name__ == '__main__':
    main()
