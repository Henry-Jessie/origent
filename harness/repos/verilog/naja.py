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


REPO = "najaeda/naja"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
CMAKE_VERSION = "3.28.4"

# The selected HWE rows span the initial SNL tree through the current NL/SV
# implementation.  All epochs use C++20/CMake; dependency gitlinks are handled
# by the case-owned preparation script after the requested commit is checked out.
REPRESENTATIVE_BASE_COMMITS = (
    "932cffd3756136632ea4e3038a0aa0d4a9020a4e",  # 2022 SNL/Boost era
    "90ce13482466c210906429dd0accc2632d1f2614",  # 2024 naja-verilog era
    "59c5a3df57c2dc8bf329cc91ca4005540d782b8b",  # 2025 NL/Python era
    "2a5ef178dcb6fc015f5c17d35c87817e7a9abab3",  # 2026 pre-slang
    "6d7199df68d6fb326bb3c62c65a9bdf759460c18",  # current slang era
)

PROFILES = {
    "ubuntu22-cmake-cxx20": Profile(
        name="ubuntu22-cmake-cxx20",
        image_name="hwe-naja-ubuntu22-cmake-cxx20:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip zip "
        "tar gzip bzip2 file findutils make cmake ninja-build ccache pkg-config "
        "gcc g++ python3 python3-dev python3-venv python3-pip "
        "bison flex libfl-dev libboost-dev libboost-system-dev "
        "libboost-filesystem-dev libboost-serialization-dev libboost-test-dev "
        "libboost-program-options-dev libboost-iostreams-dev libxml2-dev "
        "libtbb-dev capnproto libcapnp-dev zlib1g-dev libzstd-dev libffi-dev "
        "libncurses-dev libreadline-dev tcl-dev libfmt-dev "
        "iverilog verilator z3 graphviz procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV DEBIAN_FRONTEND=noninteractive \
            TZ=Etc/UTC \
            LANG=C.UTF-8 \
            LC_ALL=C.UTF-8 \
            GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CC=gcc \
            CXX=g++ \
            CMAKE_BUILD_PARALLEL_LEVEL=8 \
            MAKEFLAGS=-j8 \
            CCACHE_DIR=/root/.cache/ccache \
            CCACHE_MAXSIZE=60G
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            gcc --version && \
            g++ --version && \
            cmake --version && \
            ninja --version && \
            ccache --version && \
            bison --version && \
            flex --version && \
            capnp --version && \
            python3 --version && \
            verilator --version && \
            iverilog -V
        """
    ).strip()


def _clone_repository() -> str:
    refs = " ".join(REPRESENTATIVE_BASE_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            cd {WORKDIR} && \
            for sha in {refs}; do \
              git cat-file -e "$sha^{{commit}}" || git fetch --no-tags origin "$sha"; \
              git update-ref "refs/hwe/base/$sha" "$sha"; \
            done
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        # Checkout and dependency setup are intentionally commit-specific.  The
        # case runner may replace this whole block with its own prepare_script.
        cd {WORKDIR}
        test -f CMakeLists.txt
        if [[ -f .gitmodules ]]; then
          # Match the repository's CI (`actions/checkout: submodules: true`).
          # Several historical naja-verilog pins contain their own GoogleTest
          # gitlink; recursive initialization makes that nested project define
          # duplicate gtest/gmock targets alongside Naja's top-level copy.
          git submodule sync
          git submodule update --init --jobs 8
        fi
        rm -rf build
        cmake -S . -B build -G Ninja \
          -DCMAKE_BUILD_TYPE=Release \
          -DCMAKE_INSTALL_PREFIX=/opt/naja-install \
          -DBUILD_NAJA_PYTHON=OFF \
          -DLONG_TESTS=OFF \
          -DBUILD_SPHINX_DOCUMENTATION=OFF \
          -DBUILD_ONLY_DOC=OFF
        cmake --build build --parallel 8
        test -f build/CTestTestfile.cmake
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
        # Materialize initialized submodule gitlinks as ordinary files in the
        # prepared snapshot.  Preserve real nested .git directories created by
        # CMake FetchContent: generated update steps (notably fmt in newer Naja)
        # need that metadata when a patch causes CMake to regenerate.
        find . -mindepth 2 -type f -name .git -delete
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        """
    ).strip()


class NajaImageBase(ImageBase):
    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    # Ubuntu 22.04 supplies CMake 3.22.  The cpptrace pins in
                    # valid 2024+ Naja commits use DOWNLOAD_EXTRACT_TIMESTAMP,
                    # which needs CMake 3.24 or newer.
                    f"RUN python3 -m pip install --no-cache-dir cmake=={CMAKE_VERSION}"
                ),
                _toolchain_probe(),
                (
                    "RUN ln -sf /usr/bin/gcc /usr/local/bin/cc && \\\n"
                    "    ln -sf /usr/bin/g++ /usr/local/bin/c++"
                ),
                _clone_repository(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class NajaImageDefault(ImageDefault):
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


class NajaTemplate(RepoTemplate):
    repo = REPO
    language = "verilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return NajaImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return NajaImageDefault(self.get_profile(profile_name), task)


template = NajaTemplate()
