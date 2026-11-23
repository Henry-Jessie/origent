"""Run-private Case expansion; existing reusable templates are never removed."""
import asyncio
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from tmax_runtime.tmax_oci_images import ImageStore, image_key
from tmax_runtime.crun_backend import CrunSandboxBackend
from tmax_runtime import harbor_crun_environment as harbor_environment
from harbor.utils import env as harbor_env
from harbor.trial import trial as harbor_trial

# Each trial is a fresh Python subprocess; apply the numeric-env fix here too.
harbor_env.is_sensitive_env_key = (
    lambda key, original=harbor_env.is_sensitive_env_key:
    key != 'OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX' and original(key)
)
# Trial imports the function by name before the custom environment is created.
harbor_trial.is_sensitive_env_key = harbor_env.is_sensitive_env_key


@contextmanager
def unpack_slot(root):
    directory = root / 'unpack-slots'
    directory.mkdir(parents=True, exist_ok=True)
    limit_path = Path(os.environ['HWE_UNPACK_LIMIT_FILE'])
    while True:
        count = int(limit_path.read_text().strip())
        if not 1 <= count <= 8:
            raise ValueError('unpack concurrency must be in 1..8')
        for slot in range(count):
            handle = (directory / str(slot)).open('a')
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                handle.close()
                continue
            try:
                yield
            finally:
                handle.close()
            return
        time.sleep(1)


class LazyCaseBackend(CrunSandboxBackend):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('timeout', 21600)
        super().__init__(*args, **kwargs)
        self._case_cache = None

    def _prepare_template(self):
        key = image_key(self._image)
        protected = Path(os.environ['HWE_PROFILE_TEMPLATE_ROOT']) / key
        if (protected / '.ready').exists():
            return protected
        directory = self._local_root / 'case-expansions'
        directory.mkdir(parents=True, exist_ok=True)
        self._case_cache = Path(tempfile.mkdtemp(prefix='case-', dir=directory))
        store = ImageStore(self._oci_root, self._case_cache, self._proxy)
        store.initialize()
        started = time.time()
        with unpack_slot(self._local_root):
            template = store.unpack_cached(self._image, store.cached_keys())
        print(json.dumps({'event': 'case_image_ready', 'image': self._image,
                          'seconds': time.time() - started, 'case_cache': str(self._case_cache)}), flush=True)
        return template

    def close(self):
        super().close()
        if self._case_cache is not None:
            shutil.rmtree(self._case_cache)
            print(json.dumps({'event': 'case_expansion_removed', 'path': str(self._case_cache)}), flush=True)
            self._case_cache = None


# This binding is confined to this new Harbor process. Existing services are unchanged.
harbor_environment.CrunSandboxBackend = LazyCaseBackend


class DynamicCaseEnvironment(harbor_environment.CrunHarborEnvironment):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._agent_saved = False
        self._copy_failed = False

    async def download_dir(self, source_dir, target_dir):
        try:
            await super().download_dir(source_dir, target_dir)
        except OSError:
            if str(source_dir).rstrip('/') in ('/logs/agent', '/logs/verifier'):
                self._copy_failed = True
            raise
        if str(source_dir).rstrip('/') == '/logs/agent':
            self._agent_saved = True

    async def stop(self, delete):
        if self._backend is not None and (self._copy_failed or not self._agent_saved):
            self.logger.error('Retaining Case environment because agent artifacts were not fully saved: %s',
                              self._backend.bundle)
            # Stop the container, but preserve the failed trial's files for inspection.
            if self._backend.container_id is not None:
                cid = self._backend.container_id
                await asyncio.to_thread(subprocess.run, self._backend._crun_command('kill', cid, 'KILL'), check=True)
                await asyncio.to_thread(subprocess.run, self._backend._crun_command('delete', '-f', cid), check=True)
            return
        await super().stop(delete)
