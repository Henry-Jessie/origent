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


REPO = "chipsalliance/UHDM"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
PROFILES = {
    "gcc12-cmake-make": Profile(
        name="gcc12-cmake-make",
        image_name="hwe-uhdm-gcc12-cmake-make:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "build-essential make gcc-12 g++-12 cmake ninja-build ccache "
        "autoconf automake libtool m4 pkg-config "
        "python3 python-is-python3 python3-dev python3-venv python3-pip "
        "python3-setuptools python3-wheel "
        "tcl tcl-dev swig uuid-dev zlib1g-dev libgoogle-perftools-dev "
        "xsltproc procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            CC=gcc-12 \\
            CXX=g++-12 \\
            CMAKE_BUILD_PARALLEL_LEVEL=8 \\
            CTEST_PARALLEL_LEVEL=1
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc-12 --version && \\
            g++-12 --version && \\
            cmake --version && \\
            ninja --version && \\
            python3 --version && \\
            printf 'puts [info patchlevel]\\n' | tclsh && \\
            swig -version
        """
    ).strip()


def _prepare_helper() -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}

        if [[ -f .gitmodules ]]; then
          git submodule sync --recursive
          git submodule update --init --recursive
        fi

        rm -rf build dbuild
        if [[ -f CMakeLists.txt ]]; then
          cmake -S . -B build -G "Unix Makefiles" \\
            -DCMAKE_BUILD_TYPE=Release \\
            -DCMAKE_C_COMPILER=gcc-12 \\
            -DCMAKE_CXX_COMPILER=g++-12 \\
            -DUHDM_BUILD_TESTS=ON
          if [[ $# -gt 0 ]]; then
            cmake --build build --target "$@" -- -j8
          else
            cmake --build build -- -j8
            ctest --test-dir build --output-on-failure
          fi
        elif [[ -f Makefile ]]; then
          if [[ $# -gt 0 ]]; then
            make -j8 "$@"
          else
            make -j8
          fi
        else
          echo "[UHDM] no supported Make or CMake entry point" >&2
          exit 20
        fi
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[UHDM] preparing candidate baseline {base_commit}"
        /usr/local/bin/hwe-uhdm-prepare
        if [[ -f CMakeLists.txt ]]; then
          test -d build
          ctest --test-dir build --show-only
        else
          test -x unittest
        fi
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
        printf '/build/\n/dbuild/\n' > .git/info/exclude
        git add -A -- .
        git commit -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        """
    ).strip()


class UhdmImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                "RUN python3 -m pip install --no-cache-dir orderedmultidict",
                (
                    "RUN ln -sf /usr/bin/gcc-12 /usr/local/bin/gcc && \\\n"
                    "    ln -sf /usr/bin/g++-12 /usr/local/bin/g++ && \\\n"
                    "    ln -sf /usr/bin/gcc-12 /usr/local/bin/cc && \\\n"
                    "    ln -sf /usr/bin/g++-12 /usr/local/bin/c++"
                ),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                "COPY hwe-uhdm-prepare /usr/local/bin/hwe-uhdm-prepare",
                "RUN chmod 0755 /usr/local/bin/hwe-uhdm-prepare",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [FileSpec("hwe-uhdm-prepare", _prepare_helper() + "\n")]


class UhdmImageDefault(ImageDefault):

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
                _checkout_source_script(self.task.base_commit),
                setup_script.rstrip(),
                _prepared_snapshot_script(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class UhdmTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return UhdmImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return UhdmImageDefault(self.get_profile(profile_name), task)


template = UhdmTemplate()
