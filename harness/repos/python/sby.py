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


REPO = "YosysHQ/sby"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
YOSYS_COMMITS = {
    "legacy-rtlil-alias": "d29499a10f0eaa1fc128de11b90e8fb9819c07f2",
    "modern-yosys062": "ba8a0f5adf9a5f78826edbef7e3851429d185515",
}
PROFILES = {
    "legacy-rtlil-alias": Profile(
        name="legacy-rtlil-alias",
        image_name="hwe-sby-legacy-rtlil-alias:v1",
        base_image="python:3.11-bookworm",
        workdir=WORKDIR,
    ),
    "modern-yosys062": Profile(
        name="modern-yosys062",
        image_name="hwe-sby-modern-yosys062:v1",
        base_image="python:3.11-bookworm",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1 \\
            LC_ALL=C.UTF-8 \\
            LANG=C.UTF-8
        """
    ).strip()


def _os_install() -> str:
    packages = (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip zip "
        "tar gzip bzip2 file findutils make gcc g++ bison flex gawk pkg-config "
        "libreadline-dev tcl-dev libffi-dev libfl-dev zlib1g-dev "
        "iverilog verilator z3 boolector sqlite3 graphviz procps less"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \\
            apt-get install -y --no-install-recommends {packages} && \\
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _yosys_install(yosys_commit: str) -> str:
    return dedent(
        f"""
        RUN git init /opt/yosys-src && \\
            git -C /opt/yosys-src remote add origin https://github.com/YosysHQ/yosys.git && \\
            git -C /opt/yosys-src fetch --depth 1 origin {yosys_commit} && \\
            git -C /opt/yosys-src checkout --detach FETCH_HEAD && \\
            git -C /opt/yosys-src submodule update --init --recursive --depth 1 && \\
            make -C /opt/yosys-src config-gcc && \\
            make -C /opt/yosys-src -j8 && \\
            make -C /opt/yosys-src install && \\
            rm -rf /opt/yosys-src
        """
    ).strip()


def _python_install() -> str:
    return dedent(
        """
        RUN python3 -m pip install --no-cache-dir \\
              'pip<26' \\
              'xmlschema==3.4.3'
        """
    ).strip()


def _sby_runtime_install() -> str:
    return dedent(
        """
        RUN python3 -m pip install --no-cache-dir \\
              'click==8.1.8'
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            python3 --version && \\
            python3 -m pip --version && \\
            gcc --version && \\
            make --version && \\
            yosys -V && \\
            command -v yosys-smtbmc && \\
            command -v yosys-abc && \\
            yosys-abc -c quit >/dev/null && \\
            iverilog -V && \\
            verilator --version && \\
            z3 --version && \\
            boolector --version && \\
            python3 -c 'import sqlite3, xmlschema; print(xmlschema.__version__)'
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[sby] installing checked-out source {base_commit}"
        test -f Makefile
        test -f sbysrc/sby.py
        python3 -m compileall -q sbysrc
        make install PREFIX=/usr/local YOSYS_RELEASE_VERSION='SBY HWE profile'
        sby --help >/dev/null
        """
    ).strip()


class SbyImageBase(ImageBase):

    def dockerfile(self) -> str:
        yosys_commit = YOSYS_COMMITS[self.profile.name]
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                _os_install(),
                _python_install(),
                _yosys_install(yosys_commit),
                _sby_runtime_install(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class SbyImageDefault(ImageDefault):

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
            self.task.base_commit,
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


class SbyTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return SbyImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return SbyImageDefault(self.get_profile(profile_name), task)


template = SbyTemplate()
