from __future__ import annotations

import shlex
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


REPO = "fastmachinelearning/hls4ml"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-py27-scripts": Profile(
        name="legacy-py27-scripts",
        image_name="hwe-hls4ml-legacy-py27:v2",
        base_image="python:2.7-buster",
        workdir=WORKDIR,
    ),
    "classic-py38-setuptools": Profile(
        name="classic-py38-setuptools",
        image_name="hwe-hls4ml-classic-py38:v2",
        base_image="python:3.8-bookworm",
        workdir=WORKDIR,
    ),
    "modern-py310-pyproject": Profile(
        name="modern-py310-pyproject",
        image_name="hwe-hls4ml-modern-py310:v2",
        base_image="python:3.10-bookworm",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils rsync procps less "
        "make gcc g++ gfortran cmake ninja-build pkg-config libffi-dev swig tcl"
    )


def _runtime_env() -> str:
    return (
        "ENV GIT_LFS_SKIP_SMUDGE=1 GIT_TERMINAL_PROMPT=0 "
        "PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore "
        "PYTHONUNBUFFERED=1 HDF5_USE_FILE_LOCKING=FALSE "
        "MPLBACKEND=Agg TF_CPP_MIN_LOG_LEVEL=2"
    )


def _os_install(profile_name: str) -> str:
    packages = _base_os_packages()
    if profile_name == "legacy-py27-scripts":
        return (
            "RUN printf '%s\\n' "
            "'deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20200414T000000Z buster main' "
            "'deb [check-valid-until=no] http://snapshot.debian.org/archive/debian-security/20200414T000000Z buster/updates main' "
            "'deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20200414T000000Z buster-updates main' "
            "> /etc/apt/sources.list && "
            "apt-get -o Acquire::Check-Valid-Until=false update && "
            f"apt-get install -y --no-install-recommends {packages} && "
            "rm -rf /var/lib/apt/lists/*"
        )
    return (
        "RUN apt-get -o Acquire::Check-Date=false update && "
        f"apt-get install -y --no-install-recommends {packages} && "
        "rm -rf /var/lib/apt/lists/*"
    )


def _toolchain_probe() -> str:
    return (
        "RUN git --version && python --version && python -m pip --version && "
        "gcc --version && g++ --version && cmake --version && ninja --version && "
        "printf 'puts [info patchlevel]\\n' | tclsh"
    )


def _fetch_missing_commit_stage(workdir: str, base_commit: str) -> str:
    quoted_commit = shlex.quote(base_commit)
    return dedent(
        f"""
        cd {shlex.quote(workdir)}
        base_commit={quoted_commit}
        if ! git cat-file -e "${{base_commit}}^{{commit}}" 2>/dev/null; then
          echo "[hls4ml] fetching historical base ${{base_commit}}"
          git fetch --no-tags origin "${{base_commit}}"
        fi
        git cat-file -e "${{base_commit}}^{{commit}}"
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-py27-scripts":
        return dedent(
            f"""
            echo "[hls4ml] prepare legacy script tree {base_commit}"
            test ! -f setup.py
            test -d keras-to-hls
            python -m pip install --upgrade 'pip<21' 'setuptools<45' 'wheel<0.35'
            python -m pip install 'numpy==1.16.6' 'h5py==2.10.0' 'PyYAML==5.3.1' 'six<2' 'enum34<2'
            (
              cd keras-to-hls
              python keras-to-hls.py --help >/dev/null
            )
            """
        ).strip()
    if profile_name == "classic-py38-setuptools":
        return dedent(
            f"""
            echo "[hls4ml] prepare setuptools tree {base_commit}"
            test -f setup.py
            test -f setup.cfg
            test -d hls4ml
            python -m pip install --upgrade 'pip<25' 'setuptools<70' 'wheel<0.44' 'setuptools_scm[toml]<8'
            python -m pip install \
              'numpy<1.25' 'h5py<3.11' 'PyYAML<7' 'six<2' \
              'onnx<1.16' 'calmjs.parse' 'tabulate' 'pytest<8'
            python -m pip install --no-deps --no-build-isolation -e .
            python -m pip show hls4ml
            python -m pytest --version
            """
        ).strip()
    return dedent(
        f"""
        echo "[hls4ml] prepare pyproject tree {base_commit}"
        test -f pyproject.toml
        test ! -f setup.py
        test -d hls4ml
        python -m pip install --upgrade pip setuptools wheel 'setuptools-scm>=8,<10'
        python -m pip install --no-build-isolation -e .
        python -m pip install pytest
        python -c 'import hls4ml; print(hls4ml.__version__)'
        python -m pytest --version
        """
    ).strip()


class Hls4mlImageBase(ImageBase):

    def dockerfile(self) -> str:
        stages = [
            f"FROM {self.base_image}",
            "ENV DEBIAN_FRONTEND=noninteractive",
            _runtime_env(),
            _os_install(self.profile.name),
            _toolchain_probe(),
        ]
        if self.profile.name == "classic-py38-setuptools":
            stages.append("RUN python -m pip install 'pyparsing<4'")
        stages.extend(
            [
                f"RUN mkdir -p /workspace && git clone --no-single-branch https://github.com/{REPO}.git {self.workdir}",
                (
                    'LABEL org.opencontainers.image.source="https://github.com/'
                    f'{REPO}" hwe.repo="{REPO}" hwe.profile="{self.profile.name}"'
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )
        return "\n\n".join(stages)


class Hls4mlImageDefault(ImageDefault):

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
                + _fetch_missing_commit_stage(self.workdir, self.task.base_commit),
                checkout_source_stage(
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


class Hls4mlTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return Hls4mlImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return Hls4mlImageDefault(self.get_profile(profile_name), task)


template = Hls4mlTemplate()
