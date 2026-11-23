"""RL-only memory protection around the existing Case environment."""
import asyncio
import json
import os
from pathlib import Path
import subprocess

from case_runtime import DynamicCaseEnvironment
from sandbox_memory_guard import ResourceLimitExceeded, SandboxMemoryGuard


class GuardedCaseEnvironment(DynamicCaseEnvironment):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._guard = None
        self._guard_task = None

    async def start(self, force_build):
        await super().start(force_build)
        state = await asyncio.to_thread(subprocess.run,
            self._backend._crun_command('state', self._backend.container_id),
            check=True, capture_output=True, text=True)
        self._guard = SandboxMemoryGuard(json.loads(state.stdout)['pid'],
            self._backend.container_id, Path(os.environ['HWE_RESOURCE_GUARD_MARKER']),
            int(os.environ['HWE_SANDBOX_MEMORY_BYTES']),
            self._backend._crun_command('kill', self._backend.container_id, 'KILL'))
        self._guard_task = asyncio.create_task(self._guard.monitor())

    async def exec(self, *args, **kwargs):
        # Base start() itself uses exec before the guard is installed.
        if self._guard_task is None:
            return await super().exec(*args, **kwargs)
        command = asyncio.create_task(super().exec(*args, **kwargs))
        try:
            done, _ = await asyncio.wait([command, self._guard_task],
                                         return_when=asyncio.FIRST_COMPLETED)
            if self._guard_task in done:
                self._guard_task.result()  # Surface the precise guard exception.
            return await command
        finally:
            if not command.done():
                command.cancel()
                await asyncio.gather(command, return_exceptions=True)

    async def stop(self, delete):
        try:
            if self._guard_task is not None:
                self._guard_task.cancel()
                try:
                    await self._guard_task
                except (asyncio.CancelledError, ResourceLimitExceeded):
                    pass
        finally:
            if (self._guard is not None and self._guard.triggered
                    and self._backend is not None
                    and (self._copy_failed or not self._agent_saved)):
                # PID1 is already dead. Preserve files exactly as the base class
                # does on artifact-copy failure, without trying a second kill.
                self.logger.error('Retaining resource-aborted sandbox: %s', self._backend.bundle)
                await asyncio.to_thread(subprocess.run,
                    self._backend._crun_command('delete', '-f', self._backend.container_id),
                    check=True)
            else:
                await super().stop(delete)
