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


REPO = "enjoy-digital/litedram"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "py310-hdl": Profile(
        name="py310-hdl",
        image_name="hwe-litedram-py310-hdl:v1",
        base_image="python:3.10-bookworm",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            PIP_DISABLE_PIP_VERSION_CHECK=1 \
            PIP_ROOT_USER_ACTION=ignore \
            PYTHONUNBUFFERED=1
        """
    ).strip()


def _os_install() -> str:
    packages = (
        "git ca-certificates bash curl wget jq patch diffutils file findutils "
        "xz-utils unzip zip tar gzip bzip2 procps less "
        "build-essential pkg-config autoconf automake ccache help2man "
        "flex bison libfl-dev zlib1g-dev libevent-dev libjson-c-dev "
        "meson ninja-build iverilog verilator ghdl gcc-riscv64-unknown-elf"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \
            apt-get install -y --no-install-recommends {packages} && \
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _toolchain_setup() -> str:
    return dedent(
        """
        RUN python -m pip install --upgrade \
                'pip<26' 'setuptools<76' wheel \
                pytest pyyaml requests pexpect meson ninja && \
            git --version && \
            python --version && \
            gcc --version && \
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
        echo "[litedram] prepare setuptools/Python/HDL tree {base_commit}"
        test -f setup.py
        test -d litedram
        test -d test
        python -m pip install --upgrade 'pip<26' 'setuptools<76' wheel
        python -m pip install migen litex
        python -m pip install -e .
        python - <<'PY'
        import litedram
        import litex
        import migen
        print("LiteDRAM, LiteX, and Migen imports succeeded")
        PY
        """
    ).strip()


class LiteDRAMImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                _os_install(),
                _toolchain_setup(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class LiteDRAMImageDefault(ImageDefault):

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


class LiteDRAMTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return LiteDRAMImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return LiteDRAMImageDefault(self.get_profile(profile_name), task)


template = LiteDRAMTemplate()
