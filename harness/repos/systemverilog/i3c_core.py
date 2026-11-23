from __future__ import annotations

from textwrap import dedent

from harness.repos.common import (
    FileSpec,
    ImageBase,
    ImageDefault,
    PreparedTaskSpec,
    Profile,
    RepoTemplate,
    lowercase_repo_workdir,
    prepared_snapshot_stage,
)


REPO = "chipsalliance/i3c-core"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "py311-verilator-v5": Profile(
        name="py311-verilator-v5",
        image_name="hwe-i3c-core-py311-verilator-v5:v1",
        base_image="python:3.11-bookworm",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1 \\
            I3C_ROOT_DIR={WORKDIR} \\
            CALIPTRA_ROOT={WORKDIR}/third_party/caliptra-rtl
        """
    ).strip()


def _os_install() -> str:
    packages = (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip zip "
        "tar gzip bzip2 file findutils make gcc g++ pkg-config ccache procps less "
        "autoconf automake libtool flex bison gperf help2man perl "
        "libfl-dev zlib1g-dev libevent-dev"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \\
            apt-get install -y --no-install-recommends {packages} && \\
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _simulator_install() -> str:
    return dedent(
        """
        RUN git clone --depth 1 --branch v5.024 \
              https://github.com/verilator/verilator.git /tmp/verilator && \
            cd /tmp/verilator && \
            autoconf && \
            ./configure && \
            make -j8 && \
            make install && \
            cd / && \
            rm -rf /tmp/verilator && \
            git clone --depth 1 --branch v12_0 \
              https://github.com/steveicarus/iverilog.git /tmp/iverilog && \
            cd /tmp/iverilog && \
            sh autoconf.sh && \
            ./configure && \
            make -j8 && \
            make install && \
            ldconfig && \
            cd / && \
            rm -rf /tmp/iverilog
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            python --version && \
            python -m pip --version && \
            gcc --version && \
            g++ --version && \
            make --version && \
            verilator --version && \
            iverilog -V
        """
    ).strip()


def _checkout_with_required_submodules(base_commit: str) -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        git checkout --force {base_commit}
        git submodule sync --recursive
        git submodule update --init --recursive --jobs 8 \
          third_party/caliptra-rtl third_party/cocotbext-i3c

        modules_tmp=/tmp/i3c-core-git-modules
        rm -rf "$modules_tmp"
        if [ -d .git/modules ]; then
          mv .git/modules "$modules_tmp"
        fi
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        if [ -d "$modules_tmp" ]; then
          mv "$modules_tmp" .git/modules
        fi
        git add -A -- .
        git commit -m "source baseline snapshot"
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[i3c-core] prepare Python/Cocotb tree {base_commit}"
        test -f requirements.txt
        test -f verification/cocotb/noxfile.py
        test -d third_party/caliptra-rtl/src
        test -f third_party/cocotbext-i3c/pyproject.toml
        python -m pip install --upgrade 'pip<26' setuptools wheel
        python -m pip install -r requirements.txt
        python -m nox --version
        cocotb-config --version
        verilator --version
        iverilog -V
        """
    ).strip()


class I3CCoreImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                _os_install(),
                _simulator_install(),
                "RUN python -m pip install --upgrade 'pip<26' setuptools wheel uv",
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} submodule update --init --recursive --jobs 8 \\\n"
                    "      third_party/caliptra-rtl third_party/cocotbext-i3c"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class I3CCoreImageDefault(ImageDefault):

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
                + _checkout_with_required_submodules(self.task.base_commit),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class I3CCoreTemplate(RepoTemplate):
    repo = REPO
    language = "systemverilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return I3CCoreImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return I3CCoreImageDefault(self.get_profile(profile_name), task)


template = I3CCoreTemplate()
