"""Poll a private sandbox PID namespace; never signal the host namespace."""
import asyncio
import json
import logging
import os
from pathlib import Path
import subprocess
import time

LOGGER = logging.getLogger(__name__)


class ResourceLimitExceeded(RuntimeError):
    pass


class SandboxMemoryGuard:
    def __init__(self, pid, container_id, marker, limit_bytes, kill_command):
        if limit_bytes <= 0:
            raise ValueError("Sandbox memory limit must be positive")
        self.pid = pid
        self.container_id = container_id
        self.marker = Path(marker)
        self.limit_bytes = limit_bytes
        self.peak_pss = 0
        self.triggered = False
        self.kill_command = kill_command
        self.start_time = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19]
        self.namespace = os.readlink(f"/proc/{pid}/ns/pid")
        status = Path(f"/proc/{pid}/status").read_text()
        nspid = next(line.split()[1:] for line in status.splitlines()
                     if line.startswith("NSpid:"))
        if self.namespace == os.readlink('/proc/self/ns/pid') or nspid[-1] != '1':
            raise ValueError("Memory guard requires the init of a private PID namespace")
        if self.exited() or os.readlink(f"/proc/{pid}/ns/pid") != self.namespace:
            raise ProcessLookupError(pid)
        # This proc mount lists the sandbox's namespace, including crun exec
        # commands whose host PPID chain does not pass through sandbox PID1.
        self.proc_root = Path(f'/proc/{pid}/root/proc')
        if (self.proc_root / '1/stat').read_text().rsplit(')', 1)[1].split()[19] != self.start_time:
            raise ValueError('Sandbox /proc does not belong to its PID1')

    def exited(self):
        try:
            fields = Path(f'/proc/{self.pid}/stat').read_text().rsplit(')', 1)[1].split()
        except (FileNotFoundError, ProcessLookupError):
            return True
        return fields[0] == 'Z' or fields[19] != self.start_time

    def snapshot(self):
        """Cheap RSS screen, then PSS confirmation to avoid double-counting forks."""
        resident = {}
        page_size = os.sysconf('SC_PAGE_SIZE')
        with os.scandir(self.proc_root) as entries:
            for entry in entries:
                if not entry.name.isdigit():
                    continue
                try:
                    fields = Path(entry.path, 'stat').read_text().rsplit(')', 1)[1].split()
                except (FileNotFoundError, ProcessLookupError):
                    continue  # Processes may exit between /proc reads.
                pid = int(entry.name)
                resident[pid] = int(fields[21]) * page_size
        processes = list(resident)
        rss = sum(resident[pid] for pid in processes)
        if rss <= self.limit_bytes:
            return rss, 0, processes
        pss = 0
        for pid in processes:
            try:
                lines = (self.proc_root / str(pid) / 'smaps_rollup').read_text().splitlines()
            except (FileNotFoundError, ProcessLookupError):
                continue
            pss += sum(int(line.split()[1]) * 1024 for line in lines
                       if line.startswith('Pss:'))
        return rss, pss, processes

    async def monitor(self):
        while not self.exited():
            rss, pss, pids = self.snapshot()
            self.peak_pss = max(self.peak_pss, pss)
            if pss > self.limit_bytes and not self.exited():
                record = dict(reason='sandbox_memory_limit', timestamp=time.time(),
                              container_id=self.container_id, init_pid=self.pid,
                              pid_namespace=self.namespace, limit_bytes=self.limit_bytes,
                              rss_bytes=rss, pss_bytes=pss, peak_pss_bytes=self.peak_pss,
                              pids=pids, pid_numbering='sandbox')
                # Outside rootfs, written and synced BEFORE killing the sandbox.
                with self.marker.open('x') as output:
                    json.dump(record, output)
                    output.write('\n')
                    output.flush()
                    os.fsync(output.fileno())
                self.triggered = True
                LOGGER.error('Sandbox memory limit: %s', json.dumps(record))
                # This host lacks pidfd. crun addresses the unique container ID;
                # the init start time is checked again immediately before kill.
                if not self.exited():
                    subprocess.run(self.kill_command, check=True, capture_output=True)
                raise ResourceLimitExceeded(json.dumps(record))
            await asyncio.sleep(1)
        raise RuntimeError(f'Sandbox init exited: {self.container_id}')


def cleanup_worker_containers(worker_pid):
    """After a trial child exits, stop only containers created by that child."""
    root = Path(os.environ.get('ORIGENT_OCI_LOCAL_ROOT') or os.environ['TMAX_OCI_LOCAL_ROOT'])
    base = ['crun', '--root', str(root / 'crun'), '--cgroup-manager=disabled']
    rows = json.loads(subprocess.check_output(base + ['list', '--format=json'], text=True))
    selected = [row for row in rows if row['id'].startswith(f'tmax-{worker_pid}-')]
    for row in selected:
        if Path(row['bundle']).parent != root / 'episodes':
            raise ValueError(f'Unexpected sandbox bundle: {row["bundle"]}')
        subprocess.run(base + ['delete', '--force', row['id']], check=True, timeout=30)
        LOGGER.warning('Stopped residual sandbox for trial worker %s: %s; files preserved',
                       worker_pid, row['id'])
    return [row['id'] for row in selected]

def resource_response(trial_dir):
    """Keep the existing HTTP float field, but explicitly invalidate its reward."""
    marker = Path(trial_dir) / 'resource-limit.json'
    if not marker.exists():
        return None
    record = json.loads(marker.read_text())
    return dict(reward=0.0, exit_status='ResourceLimitExceeded',
                exit_status_detail=record['reason'], trial_dir=str(trial_dir),
                agent_metrics={'resource_limit': record},
                eval_report={'reward': None, 'resource_abort': record},
                error={'type': 'ResourceLimitExceeded', 'message': record['reason']},
                compose_project=None)
