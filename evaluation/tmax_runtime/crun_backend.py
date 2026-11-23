"""Daemonless OCI sandbox backend for TMax agent trajectories."""

from __future__ import annotations

import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import uuid
from dataclasses import dataclass
from pathlib import Path


DEFAULT_WORK_ROOT = Path(os.environ.get("ORIGENT_WORK_ROOT", "/tmp/origent-runtime"))
DEFAULT_LOCAL_ROOT = Path(os.environ.get("ORIGENT_OCI_LOCAL_ROOT", "/tmp/origent-oci-local"))
DEFAULT_PROXY = os.environ.get("ORIGENT_OCI_PROXY", "")
MAX_OUTPUT_BYTES = 1_000_000


@dataclass(frozen=True)
class ExecutionResult:
    stdout: str
    stderr: str
    exit_code: int


class CrunSandboxBackend:
    """Run one stateful agent sandbox as a nested OCI container."""

    def __init__(
        self,
        image: str,
        *,
        timeout: int = 7200,
        work_root: Path = DEFAULT_WORK_ROOT,
        local_root: Path = DEFAULT_LOCAL_ROOT,
        workdir: str | None = None,
        proxy: str = DEFAULT_PROXY,
        offline: bool = False,
    ):
        self._image = image
        self._timeout = timeout
        self._work_root = Path(work_root)
        self._requested_workdir = workdir
        self._default_cwd: str | None = None
        self._local_root = Path(
            os.environ.get(
                "ORIGENT_OCI_LOCAL_ROOT",
                os.environ.get("TMAX_OCI_LOCAL_ROOT", str(local_root)),
            )
        )
        self._oci_root = Path(
            os.environ.get(
                "ORIGENT_OCI_ROOT",
                os.environ.get(
                    "TMAX_OCI_ROOT",
                    str(self._work_root / "sandbox" / "tmax_oci"),
                ),
            )
        )
        self._proxy = proxy
        self._offline = offline
        self._container_id: str | None = None
        self._bundle: Path | None = None

    @property
    def container_id(self) -> str | None:
        return self._container_id

    @property
    def bundle(self) -> Path | None:
        return self._bundle

    @property
    def default_cwd(self) -> str | None:
        return self._default_cwd

    @staticmethod
    def _resolve_cwd(requested: str | None, image_cwd: str | None) -> str:
        cwd = requested or image_cwd or "/"
        if not cwd.startswith("/"):
            raise ValueError(f"Container working directory must be absolute: {cwd!r}")
        return cwd

    @property
    def _crun_root(self) -> Path:
        return self._local_root / "crun"

    @property
    def _image_manager(self) -> Path:
        return Path(__file__).resolve().parent / "tmax_oci_images.py"

    def _crun_command(self, *args: str) -> list[str]:
        return [
            "crun",
            "--root",
            str(self._crun_root),
            "--cgroup-manager=disabled",
            *args,
        ]

    def _prepare_template(self) -> Path:
        result = subprocess.run(
            [
                sys.executable,
                str(self._image_manager),
                "--root",
                str(self._oci_root),
                "--local-root",
                str(self._local_root),
                "--proxy",
                self._proxy,
                "prepare",
                self._image,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return Path(json.loads(result.stdout.strip().splitlines()[-1])["template"])

    @staticmethod
    def _offline_seccomp() -> dict:
        return {
            "defaultAction": "SCMP_ACT_ALLOW",
            "architectures": ["SCMP_ARCH_X86_64"],
            "syscalls": [
                {
                    "names": ["socket"],
                    "action": "SCMP_ACT_ERRNO",
                    "errnoRet": 1,
                    "args": [{"index": 0, "value": family, "op": "SCMP_CMP_EQ"}],
                }
                for family in (2, 10)
            ],
        }

    def start(self) -> None:
        if self._container_id is not None:
            raise RuntimeError("Sandbox already started")

        template = self._prepare_template()
        container_id = f"tmax-{os.getpid()}-{uuid.uuid4().hex[:12]}"
        bundle = self._local_root / "episodes" / container_id
        bundle.parent.mkdir(parents=True, exist_ok=True)
        self._crun_root.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["cp", "-a", "--reflink=always", str(template), str(bundle)],
            check=True,
        )

        rootfs = bundle / "rootfs"
        for path in ("workspace", "output", "logs/verifier", "tmp"):
            (rootfs / path).mkdir(parents=True, exist_ok=True)

        config_path = bundle / "config.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        process = config["process"]
        proxy_names = {
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
            "http_proxy",
            "https_proxy",
            "all_proxy",
            "NO_PROXY",
            "no_proxy",
        }
        process["env"] = [
            item
            for item in process.get("env", [])
            if item.partition("=")[0] not in proxy_names
        ]
        self._default_cwd = self._resolve_cwd(
            self._requested_workdir, process.get("cwd")
        )
        config["process"]["args"] = ["/bin/sh", "-c", "while :; do sleep 3600; done"]
        config["process"]["cwd"] = self._default_cwd
        if self._offline:
            config["linux"]["seccomp"] = self._offline_seccomp()
        runtime_config = bundle / "config.runtime.json"
        runtime_config.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")

        try:
            with (bundle / "crun-start.log").open("wb") as log:
                subprocess.run(
                    self._crun_command(
                        "run",
                        "-d",
                        "--config",
                        str(runtime_config),
                        "--bundle",
                        str(bundle),
                        container_id,
                    ),
                    check=True,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
        except Exception:
            subprocess.run(
                self._crun_command("delete", "-f", container_id),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            shutil.rmtree(bundle)
            raise

        self._container_id = container_id
        self._bundle = bundle

    def run_command(self, command: str, timeout: int | None = None) -> ExecutionResult:
        if self._container_id is None:
            raise RuntimeError("Sandbox not started")

        effective_timeout = self._timeout if timeout is None else timeout
        wrapped = (
            f"timeout --signal=TERM --kill-after=10 {effective_timeout} "
            f"/bin/bash -c {shlex.quote(command)}"
        )
        result = subprocess.run(
            self._crun_command(
                "exec",
                "--no-new-privs",
                self._container_id,
                "/bin/bash",
                "-c",
                wrapped,
            ),
            capture_output=True,
            timeout=effective_timeout + 15,
        )
        stdout = result.stdout[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
        stderr = result.stderr[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
        if result.returncode == 124:
            stderr = f"Command timed out after {effective_timeout}s.\n{stderr}"
        return ExecutionResult(stdout=stdout, stderr=stderr, exit_code=result.returncode)

    def _rootfs_path(self, path: str) -> Path:
        if self._bundle is None:
            raise RuntimeError("Sandbox not started")
        if not path.startswith("/"):
            raise ValueError(f"Sandbox path must be absolute: {path}")
        rootfs = (self._bundle / "rootfs").resolve()
        target = (rootfs / path.lstrip("/")).resolve()
        target.relative_to(rootfs)
        return target

    def write_file(self, path: str, content: str | bytes) -> None:
        target = self._rootfs_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode() if isinstance(content, str) else content
        target.write_bytes(data)

    def read_file(self, path: str, binary: bool = False) -> str | bytes:
        content = self._rootfs_path(path).read_bytes()
        return content if binary else content.decode("utf-8", errors="replace")

    def put_archive(self, root: str, tar_bytes: bytes) -> None:
        destination = self._rootfs_path(root)
        destination.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:*") as archive:
            archive.extractall(destination, filter="data")

    def close(self) -> None:
        if self._container_id is None:
            return
        subprocess.run(
            self._crun_command("kill", self._container_id, "KILL"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            self._crun_command("delete", "-f", self._container_id),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        assert self._bundle is not None
        shutil.rmtree(self._bundle)
        self._container_id = None
        self._bundle = None
        self._default_cwd = None

    def __enter__(self) -> CrunSandboxBackend:
        self.start()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
