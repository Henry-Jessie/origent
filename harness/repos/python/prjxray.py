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
)


REPO = "f4pga/prjxray"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"

# Python 3.6 and the C++14 compiler generation used by the historical CI cover
# the full selected range. Commit-specific manifest changes remain case-owned.
PROFILES = {
    "py36-gcc8-cmake": Profile(
        name="py36-gcc8-cmake",
        image_name="hwe-prjxray-py36-gcc8-cmake:v1",
        base_image="python:3.6-buster",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils procps less "
        "build-essential gcc g++ cmake ninja-build pkg-config "
        "xsltproc clang-format virtualenv "
        "libboost-system-dev libboost-filesystem-dev libboost-python-dev "
        "libreadline-dev tcl-dev libffi-dev zlib1g-dev "
        "bison flex gawk iverilog verilator"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            PIP_DISABLE_PIP_VERSION_CHECK=1 \
            PIP_ROOT_USER_ACTION=ignore \
            PYTHONUNBUFFERED=1 \
            CC=gcc \
            CXX=g++
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            git-lfs version && \
            python --version && \
            cmake --version && \
            gcc --version && \
            g++ --version && \
            bison --version && \
            flex --version && \
            iverilog -V && \
            verilator --version
        """
    ).strip()


def _default_prepare_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[prjxray] preparing {base_commit}"
        test -f CMakeLists.txt
        if [[ -f .gitmodules ]]; then
          git submodule sync --recursive
          for path in \
            third_party/abseil-cpp \
            third_party/cctz \
            third_party/googletest \
            third_party/gflags \
            third_party/yaml-cpp \
            third_party/sanitizers-cmake \
            third_party/fasm \
            third_party/python-sdf-timing; do
            if git config -f .gitmodules --get-regexp path | grep -Fq " $path"; then
              git submodule update --init --recursive -- "$path"
            fi
          done
        fi
        if [[ -f requirements.txt ]]; then
          python -m venv env
          . env/bin/activate
          python -m pip install --upgrade 'pip<22' 'setuptools<60' 'wheel<0.38'
          python -m pip install --prefer-binary -r requirements.txt
          if [[ -d third_party/fasm ]] && \
             ! python -c 'import fasm' >/dev/null 2>&1; then
            if [[ -f third_party/fasm/setup.py || \
                  -f third_party/fasm/pyproject.toml ]]; then
              python -m pip install --no-deps -e third_party/fasm
            elif [[ -f third_party/fasm/fasm.py ]]; then
              site_dir="$(python -c 'import site; print(site.getsitepackages()[0])')"
              printf '%s\n' "$PWD/third_party/fasm" > \
                "$site_dir/prjxray-legacy-fasm.pth"
            fi
          fi
          if [[ -f setup.py ]]; then
            python -m pip install --no-deps -e .
          fi
        fi
        cmake -S . -B build -G Ninja \
          -DCMAKE_BUILD_TYPE=Release \
          -DCMAKE_CXX_FLAGS='-Wno-maybe-uninitialized -Wno-error=maybe-uninitialized -Wno-error=catch-value' \
          -DPRJXRAY_BUILD_TESTING=OFF
        cmake --build build --parallel 2
        test -x build/tools/bitread
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        """
    ).strip()


def _prepared_snapshot_script() -> str:
    return dedent(
        f"""
        find . -mindepth 2 -name .git -exec rm -rf {{}} +
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class PrjxrayImageBase(ImageBase):
    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                dedent(
                    f"""
                    RUN sed -i \
                          -e 's|^deb http://deb.debian.org/debian buster|# deb http://deb.debian.org/debian buster|' \
                          -e 's|^deb http://security.debian.org/debian-security buster/updates|# deb http://security.debian.org/debian-security buster/updates|' \
                          -e 's|^# deb http://snapshot.debian.org/archive/debian/20211220T000000Z buster|deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20211220T000000Z buster|' \
                          -e 's|^# deb http://snapshot.debian.org/archive/debian-security/20211220T000000Z buster/updates|deb [check-valid-until=no] http://snapshot.debian.org/archive/debian-security/20211220T000000Z buster/updates|' \
                          /etc/apt/sources.list && \
                        apt-get -o Acquire::Check-Valid-Until=false update && \
                        apt-get install -y --no-install-recommends {_base_os_packages()} && \
                        rm -rf /var/lib/apt/lists/*
                    """
                ).strip(),
                _toolchain_probe(),
                f"RUN mkdir -p /workspace && git clone --no-tags https://github.com/{REPO}.git {self.workdir}",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class PrjxrayImageDefault(ImageDefault):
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
        setup_script = self.task.prepare_script.strip() or _default_prepare_script(
            self.task.base_commit
        )
        body = "\n\n".join(
            [
                _checkout_source_script(self.task.base_commit),
                setup_script.rstrip(),
                _prepared_snapshot_script(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class PrjxrayTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return PrjxrayImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return PrjxrayImageDefault(self.get_profile(profile_name), task)


template = PrjxrayTemplate()
