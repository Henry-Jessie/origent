from __future__ import annotations

from textwrap import dedent

from harness.repos.common import (
    FileSpec,
    ImageBase,
    ImageDefault,
    PreparedTaskSpec,
    Profile,
    RepoTemplate,
    checkout_source_stage,
    lowercase_repo_workdir,
    prepared_snapshot_stage,
)


REPO = "enjoy-digital/litex"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "py310-hdl": Profile(
        name="py310-hdl",
        image_name="hwe-litex-py310-hdl:v2",
        base_image="python:3.10-bookworm",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LANG=C.UTF-8 \
            LC_ALL=C.UTF-8 \
            PIP_DISABLE_PIP_VERSION_CHECK=1 \
            PIP_ROOT_USER_ACTION=ignore \
            PYTHONUNBUFFERED=1
        """
    ).strip()


def _os_install() -> str:
    packages = (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils procps less "
        "make gcc g++ pkg-config cmake ninja-build meson bison flex bc "
        "libffi-dev libevent-dev libjson-c-dev libusb-1.0-0-dev libftdi1-dev "
        "device-tree-compiler socat iverilog verilator ghdl "
        "gcc-riscv64-unknown-elf"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \
            apt-get install -y --no-install-recommends {packages} && \
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _python_tools() -> str:
    return dedent(
        """
        RUN python -m pip install --upgrade 'pip<26' 'setuptools<76' wheel && \
            python -m pip install 'pytest<9' 'migen==0.9.2' \
                pyserial requests packaging meson
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            python --version && \
            python -m pytest --version && \
            gcc --version && \
            g++ --version && \
            riscv64-unknown-elf-gcc --version && \
            iverilog -V && \
            verilator --version && \
            ghdl --version && \
            meson --version && \
            ninja --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[litex] prepare Python/HDL tree {base_commit}"
        test -f setup.py
        test -d litex
        test -d test
        python -m pip install --no-build-isolation -e .
        python - <<'PY'
        import litex
        import migen
        from litex.soc.interconnect import wishbone
        print("[litex] imports ready", litex.__path__[0], migen.__path__[0], wishbone.__name__)
        PY
        """
    ).strip()


class LitexImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                _os_install(),
                _python_tools(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class LitexImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN bash /home/prepare.sh && rm -f /home/prepare.sh

            WORKDIR {self.workdir}
            CMD ["/bin/bash"]
            """
        ).strip()

    def files(self) -> list[FileSpec]:
        setup_script = self.task.prepare_script.strip() or _profile_setup_script(
            self.task.base_commit
        )
        body = "\n\n".join(
            [
                "#!/usr/bin/env bash\nset -euo pipefail\n\n"
                + checkout_source_stage(
                    workdir=self.workdir,
                    base_commit=self.task.base_commit,
                ),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class LitexTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return LitexImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return LitexImageDefault(self.get_profile(profile_name), task)


template = LitexTemplate()
