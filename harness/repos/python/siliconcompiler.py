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
    lowercase_repo_workdir,
    prepared_snapshot_stage,
)


REPO = "siliconcompiler/siliconcompiler"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-py39-setuptools": Profile(
        name="legacy-py39-setuptools",
        image_name="hwe-siliconcompiler-legacy-py39:v1",
        base_image="python:3.9-bookworm",
        workdir=WORKDIR,
    ),
    "modern-py311-pep621": Profile(
        name="modern-py311-pep621",
        image_name="hwe-siliconcompiler-modern-py311:v1",
        base_image="python:3.11-bookworm",
        workdir=WORKDIR,
    ),
}


def _base_os_packages(profile_name: str) -> str:
    packages = (
        "git git-lfs ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 zstd file findutils rsync procps less bc "
        "make build-essential cmake ninja-build pkg-config swig libffi-dev libssl-dev "
        "tcl graphviz xvfb libgl1 gperf bison flex libreadline-dev gawk "
        "iverilog verilator ghdl yosys nextpnr-ice40 fpga-icestorm"
    )
    if profile_name == "legacy-py39-setuptools":
        packages += " bison flex zlib1g-dev"
    return packages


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
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \\
            apt-get install -y --no-install-recommends {_base_os_packages(profile_name)} && \\
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _yosys_048_install() -> str:
    return dedent(
        """
        RUN tmpdir="$(mktemp -d)" && \\
            curl -fsSL https://github.com/YosysHQ/yosys/releases/download/v0.48/yosys.tar.gz \\
              -o "$tmpdir/yosys.tar.gz" && \\
            tar -xzf "$tmpdir/yosys.tar.gz" -C "$tmpdir" && \\
            make -C "$tmpdir" -j"$(nproc)" config-gcc && \\
            make -C "$tmpdir" -j"$(nproc)" ENABLE_LTO=0 && \\
            make -C "$tmpdir" install && \\
            rm -rf "$tmpdir" && \\
            yosys -V | grep -Eq '^Yosys 0\\.48([+ ]|$)'
        """
    ).strip()


def _python_tooling(profile_name: str) -> str:
    if profile_name == "legacy-py39-setuptools":
        return dedent(
            """
            RUN python -m pip install --upgrade \\
                  'pip<25' 'setuptools>=42,<64' 'wheel<0.46' \\
                  'scikit-build>=0.14,<0.18' 'cython<3' 'cmake<4' \\
                  'pytest>=6.2,<8' 'pytest-xdist<4' 'pytest-timeout<3' \\
                  'pytest-asyncio<0.24' 'pytest-cov<6'
            """
        ).strip()
    return dedent(
        """
        RUN python -m pip install --upgrade \\
              pip 'setuptools>=80' 'wheel<0.46' 'setuptools-scm[toml]>=8,<9' \\
              'pytest>=8,<9' 'pytest-xdist<4' 'pytest-timeout<3' \\
              pytest-asyncio pytest-cov
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            git lfs version && \\
            python --version && \\
            python -m pip --version && \\
            gcc --version && \\
            cmake --version && \\
            ninja --version && \\
            iverilog -V && \\
            verilator --version && \\
            ghdl --version && \\
            yosys -V && \\
            nextpnr-ice40 --version
        """
    ).strip()


def _toolchain_install(profile_name: str) -> str:
    stages = [
        _os_install(profile_name),
        _python_tooling(profile_name),
    ]
    if profile_name == "modern-py311-pep621":
        stages.append(_yosys_048_install())
    stages.append(_toolchain_probe())
    return "\n\n".join(stages)


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-py39-setuptools":
        return dedent(
            f"""
            echo "[siliconcompiler] prepare legacy setuptools tree {base_commit}"
            test -f setup.py
            python --version
            if test -f pyproject.toml; then
              python -m pip install --no-build-isolation -e '.[test]'
            else
              test -f requirements.txt
              python -m pip install -r requirements.txt
              python -m pip install -e .
            fi
            python -c 'import siliconcompiler; print(siliconcompiler.__file__)'
            python -m pytest --version
            """
        ).strip()
    return dedent(
        f"""
        echo "[siliconcompiler] prepare modern PEP 621 tree {base_commit}"
        test -f pyproject.toml
        test ! -f setup.py
        python --version
        python -m pip install -e '.[test]'
        python -c 'import siliconcompiler; print(siliconcompiler.__file__)'
        python -m pytest --version
        python -m pip check
        """
    ).strip()


def _scm_version_hint_stage(*, workdir: str, base_commit: str) -> str:
    return dedent(
        f"""
        cd {shlex.quote(workdir)}
        git checkout --force {shlex.quote(base_commit)}
        export SETUPTOOLS_SCM_PRETEND_VERSION_FOR_SILICONCOMPILER="$(python -m setuptools_scm)"
        echo "[siliconcompiler] preserved SCM version: $SETUPTOOLS_SCM_PRETEND_VERSION_FOR_SILICONCOMPILER"
        """
    ).strip()


def _checkout_source_stage_with_gitlinks(*, workdir: str, base_commit: str) -> str:
    return dedent(
        f"""
        cd {shlex.quote(workdir)}
        gitlink_manifest="$(mktemp)"
        git ls-tree -r {shlex.quote(base_commit)} | \\
          awk '$1 == "160000" {{print $3 "\\t" $4}}' > "$gitlink_manifest"
        git checkout --force {shlex.quote(base_commit)}

        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        while IFS=$'\\t' read -r object path; do
          git update-index --add --cacheinfo "160000,$object,$path"
        done < "$gitlink_manifest"
        rm -f "$gitlink_manifest"
        git commit -m "source baseline snapshot"
        """
    ).strip()


class SiliconCompilerImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                _toolchain_install(self.profile.name),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                (
                    f'LABEL org.hwebench.repo="{REPO}" '
                    f'org.hwebench.profile="{self.profile.name}"'
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class SiliconCompilerImageDefault(ImageDefault):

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
        source_stage = _checkout_source_stage_with_gitlinks(
            workdir=self.workdir,
            base_commit=self.task.base_commit,
        )
        if self.profile.name == "modern-py311-pep621":
            source_stage = "\n\n".join(
                [
                    _scm_version_hint_stage(
                        workdir=self.workdir,
                        base_commit=self.task.base_commit,
                    ),
                    source_stage,
                ]
            )
        body = "\n\n".join(
            [
                "#!/usr/bin/env bash\nset -euo pipefail\n\n"
                + source_stage,
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class SiliconCompilerTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return SiliconCompilerImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return SiliconCompilerImageDefault(self.get_profile(profile_name), task)


template = SiliconCompilerTemplate()
