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


REPO = "cocotb/cocotb"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-py36-make": Profile(
        name="legacy-py36-make",
        image_name="hwe-cocotb-py36-make:v1",
        base_image="python:3.6-buster",
        workdir=WORKDIR,
    ),
    "classic-py38-setuptools": Profile(
        name="classic-py38-setuptools",
        image_name="hwe-cocotb-py38-setuptools:v1",
        base_image="python:3.8-bookworm",
        workdir=WORKDIR,
    ),
    "modern-py311-src": Profile(
        name="modern-py311-src",
        image_name="hwe-cocotb-py311-src:v1",
        base_image="python:3.11",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc g++ pkg-config libffi-dev swig "
        "iverilog verilator ghdl procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1
        """
    ).strip()


def _os_install(profile_name: str) -> str:
    packages = _base_os_packages()
    if profile_name == "legacy-py36-make":
        return dedent(
            f"""
            RUN sed -i \\
                  -e 's|^deb http://deb.debian.org/debian buster|# deb http://deb.debian.org/debian buster|' \\
                  -e 's|^deb http://security.debian.org/debian-security buster/updates|# deb http://security.debian.org/debian-security buster/updates|' \\
                  -e 's|^# deb http://snapshot.debian.org/archive/debian/20211220T000000Z buster|deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20211220T000000Z buster|' \\
                  -e 's|^# deb http://snapshot.debian.org/archive/debian-security/20211220T000000Z buster/updates|deb [check-valid-until=no] http://snapshot.debian.org/archive/debian-security/20211220T000000Z buster/updates|' \\
                  /etc/apt/sources.list && \\
                apt-get -o Acquire::Check-Valid-Until=false update && \\
                apt-get install -y --no-install-recommends {packages} && \\
                rm -rf /var/lib/apt/lists/*
            """
        ).strip()
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \\
            apt-get install -y --no-install-recommends {packages} && \\
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            python --version && \\
            python-config --includes && \\
            python-config --libs && \\
            gcc --version && \\
            g++ --version && \\
            iverilog -V && \\
            verilator --version && \\
            ghdl --version
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-py36-make":
        return dedent(
            f"""
            echo "[cocotb] prepare legacy Makefile tree {base_commit}"
            test -d cocotb
            test -f makefiles/Makefile.sim
            test ! -f setup.py
            test ! -d src/cocotb
            python --version
            iverilog -V
            """
        ).strip()
    if profile_name == "classic-py38-setuptools":
        return dedent(
            f"""
            echo "[cocotb] prepare classic setuptools tree {base_commit}"
            test -f setup.py
            test -d cocotb
            test ! -d src/cocotb
            python -m pip install --upgrade 'pip<25' 'setuptools<70' wheel
            python -m pip install -e .
            cocotb-config --version
            """
        ).strip()
    return dedent(
        f"""
        echo "[cocotb] prepare modern src tree {base_commit}"
        test -f pyproject.toml
        test -d src/cocotb
        if grep -q 'setuptools>=77' pyproject.toml; then
          python -m pip install --upgrade pip setuptools wheel 'setuptools-git-versioning>=3,<4'
        else
          python -m pip install --upgrade 'pip<26' 'setuptools<76' wheel
        fi
        python -m pip install --no-build-isolation -e .
        cocotb-config --version
        """
    ).strip()


class CocotbImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                _os_install(self.profile.name),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class CocotbImageDefault(ImageDefault):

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
            self.profile.name,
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


class CocotbTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return CocotbImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return CocotbImageDefault(self.get_profile(profile_name), task)


template = CocotbTemplate()
