"""Harbor environment backed by the existing daemonless crun sandbox."""

from __future__ import annotations

import asyncio
import os
import re
import shlex
import shutil
import subprocess
import tarfile
from pathlib import Path

from harbor.environments.base import BaseEnvironment, ExecResult
from harbor.environments.capabilities import (
    EnvironmentCapabilities,
    EnvironmentResourceCapabilities,
)
from harbor.models.task.config import NetworkMode

from .crun_backend import CrunSandboxBackend, DEFAULT_LOCAL_ROOT, DEFAULT_WORK_ROOT


OPENCODE_VERSION = "1.18.22"
OPENCODE_RUNTIME = (
    DEFAULT_WORK_ROOT
    / "sandbox"
    / "agent_runtime"
    / f"opencode-{OPENCODE_VERSION}"
    / "bin"
    / "opencode"
)
OPENCODE_MODELS = OPENCODE_RUNTIME.parent.parent / "models.json"
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class CrunHarborEnvironment(BaseEnvironment):
    """Run one Harbor task in a node-local reflinked OCI bundle."""

    def __init__(self, *args, **kwargs):
        self._backend: CrunSandboxBackend | None = None
        super().__init__(*args, **kwargs)

    @staticmethod
    def type() -> str:
        return "crun"

    @classmethod
    def resource_capabilities(cls) -> EnvironmentResourceCapabilities:
        return EnvironmentResourceCapabilities()

    @property
    def capabilities(self) -> EnvironmentCapabilities:
        return EnvironmentCapabilities(disable_internet=True)

    def _validate_definition(self) -> None:
        if not self.task_env_config.docker_image:
            raise ValueError("CrunHarborEnvironment requires environment.docker_image")

    def _require_backend(self) -> CrunSandboxBackend:
        if self._backend is None:
            raise RuntimeError("Environment has not started")
        return self._backend

    @property
    def default_cwd(self) -> str | None:
        return self._require_backend().default_cwd

    @staticmethod
    def _install_opencode(backend: CrunSandboxBackend) -> None:
        if not OPENCODE_RUNTIME.is_file():
            raise FileNotFoundError(f"Missing pinned OpenCode runtime: {OPENCODE_RUNTIME}")
        assert backend.bundle is not None
        preinstalled_bin = backend.bundle / "rootfs/opt/opencode-ai/bin/.opencode"
        preinstalled_bin.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["cp", "--reflink=auto", str(OPENCODE_RUNTIME), str(preinstalled_bin)],
            check=True,
        )
        preinstalled_bin.chmod(0o755)
        destination = backend.bundle / "rootfs/usr/local/bin/opencode"
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists() or destination.is_symlink():
            destination.unlink()
        destination.symlink_to("/opt/opencode-ai/bin/.opencode")
        if not OPENCODE_MODELS.is_file():
            raise FileNotFoundError(f"Missing OpenCode model catalog: {OPENCODE_MODELS}")
        models_destination = backend.bundle / "rootfs/opt/opencode/models.json"
        models_destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(OPENCODE_MODELS, models_destination)
        compaction_plugin = Path(__file__).with_name("opencode_compaction.mjs")
        if compaction_plugin.is_file():
            shutil.copy2(compaction_plugin, models_destination.with_name("hwe_compaction.mjs"))

    async def start(self, force_build: bool) -> None:
        del force_build
        self._backend = CrunSandboxBackend(
            self.task_env_config.docker_image,
            workdir=self.task_env_config.workdir,
            proxy=os.environ.get("ORIGENT_OCI_PROXY", os.environ.get("TMAX_OCI_PROXY", "")),
            offline=self.network_policy.network_mode == NetworkMode.NO_NETWORK,
        )
        await asyncio.to_thread(self._backend.start)
        await asyncio.to_thread(self._install_opencode, self._backend)
        await self.exec(
            "mkdir -p /logs/agent /logs/artifacts /logs/verifier && "
            "chmod 777 /logs/agent /logs/artifacts /logs/verifier"
        )
        await self._upload_environment_dir_after_start()

    async def stop(self, delete: bool) -> None:
        del delete
        if self._backend is not None:
            await asyncio.to_thread(self._backend.close)
            self._backend = None

    async def upload_file(self, source_path: Path | str, target_path: str) -> None:
        data = await asyncio.to_thread(Path(source_path).read_bytes)
        await asyncio.to_thread(self._require_backend().write_file, target_path, data)

    async def upload_dir(self, source_dir: Path | str, target_dir: str) -> None:
        source = Path(source_dir)

        def make_archive() -> bytes:
            import io

            buffer = io.BytesIO()
            with tarfile.open(fileobj=buffer, mode="w") as archive:
                for child in source.iterdir():
                    archive.add(child, arcname=child.name)
            return buffer.getvalue()

        archive = await asyncio.to_thread(make_archive)
        await asyncio.to_thread(self._require_backend().put_archive, target_dir, archive)

    def _sandbox_path(self, path: str) -> Path:
        backend = self._require_backend()
        assert backend.bundle is not None
        if not path.startswith("/"):
            raise ValueError(f"Sandbox path must be absolute: {path}")
        rootfs = (backend.bundle / "rootfs").resolve()
        target = (rootfs / path.lstrip("/")).resolve()
        target.relative_to(rootfs)
        return target

    async def download_file(self, source_path: str, target_path: Path | str) -> None:
        source = self._sandbox_path(source_path)
        target = Path(target_path)
        await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.copy2, source, target)

    async def download_dir(self, source_dir: str, target_dir: Path | str) -> None:
        source = self._sandbox_path(source_dir)
        target = Path(target_dir)
        await asyncio.to_thread(target.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.copytree, source, target, dirs_exist_ok=True)

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult:
        del user  # Current TMax/HWE images run Harbor commands as root.
        merged_env = self._merge_env(env)
        prefix: list[str] = []
        if merged_env:
            for name, value in merged_env.items():
                if not _ENV_NAME.fullmatch(name):
                    raise ValueError(f"Invalid environment variable name: {name!r}")
                prefix.append(f"export {name}={shlex.quote(value)}")
        effective_cwd = cwd or self.task_env_config.workdir
        if effective_cwd is None:
            effective_cwd = self._require_backend().default_cwd
        if effective_cwd:
            prefix.append(f"cd {shlex.quote(effective_cwd)}")
        wrapped = "; ".join([*prefix, command])
        result = await asyncio.to_thread(
            self._require_backend().run_command,
            wrapped,
            timeout_sec,
        )
        return ExecResult(
            stdout=result.stdout,
            stderr=result.stderr,
            return_code=result.exit_code,
        )
