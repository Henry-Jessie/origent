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


REPO = "YosysHQ/nextpnr"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-gcc9-py38-cmake": Profile(
        name="legacy-gcc9-py38-cmake",
        image_name="hwe-nextpnr-legacy-gcc9-py38-cmake:v3",
        base_image="ubuntu:20.04",
        workdir=WORKDIR,
    ),
    "legacy-gcc11-py310-cmake": Profile(
        name="legacy-gcc11-py310-cmake",
        image_name="hwe-nextpnr-legacy-gcc11-py310-cmake:v1",
        base_image="ubuntu:22.04",
        workdir=WORKDIR,
    ),
    "gcc13-cmake": Profile(
        name="gcc13-cmake",
        image_name="hwe-nextpnr-gcc13-cmake:v2",
        base_image="ubuntu:24.04",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    common = (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc g++ cmake ninja-build ccache pkg-config bison flex gawk swig "
        "python3 python3-dev python3-venv python3-pip python3-setuptools "
        "python3-yaml python3-numpy libeigen3-dev zlib1g-dev libexpat1-dev "
        "libreadline-dev tcl-dev libffi-dev liblzma-dev libftdi1-dev "
        "libusb-1.0-0-dev libudev-dev yosys iverilog procps less"
    )
    return (
        common
        + " libboost-dev libboost-filesystem-dev libboost-program-options-dev"
        + " libboost-python-dev libboost-system-dev libboost-thread-dev"
    )


def _boost_iostreams_install() -> str:
    return dedent(
        """
        RUN apt-get -o Acquire::Check-Date=false update && \
            apt-get install -y --no-install-recommends libboost-iostreams-dev && \
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _early_findboost_compat() -> str:
    return dedent(
        """
        RUN rm -rf /usr/lib/x86_64-linux-gnu/cmake/Boost-1.71.0 && \
            ln -sf libboost_python38.so \
              /usr/lib/x86_64-linux-gnu/libboost_python3.so
        """
    ).strip()


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CC=gcc \
            CXX=g++ \
            CCACHE_DIR=/root/.cache/ccache \
            CCACHE_MAXSIZE=20G
        """
    ).strip()


def _toolchain_probe() -> str:
    commands = [
        "git --version",
        "gcc --version",
        "g++ --version",
        "cmake --version",
        "ninja --version",
        "python3 --version",
        "yosys -V",
        "iverilog -V",
    ]
    return "RUN " + " && \\\n    ".join(commands)


def _clone_repository() -> str:
    return dedent(
        f"""
        RUN mkdir -p /workspace && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            cd {WORKDIR} && \
            git fetch --no-tags origin \
              refs/pull/1052/head:refs/remotes/origin/hwe-pr-1052-head \
              refs/pull/1510/head:refs/remotes/origin/hwe-pr-1510-head
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[nextpnr] preparing generic CMake baseline {base_commit}"
        test -f CMakeLists.txt

        rm -rf build
        cmake -S . -B build -G Ninja \
          -DARCH=generic \
          -DBUILD_GUI=OFF \
          -DBUILD_PYTHON=OFF \
          -DBUILD_TESTS=OFF \
          -DCMAKE_BUILD_TYPE=Release \
          -DCMAKE_C_COMPILER=gcc \
          -DCMAKE_CXX_COMPILER=g++ \
          -DCMAKE_CXX_COMPILER_LAUNCHER=ccache
        cmake --build build --target nextpnr-generic -- -j8
        test -x build/nextpnr-generic
        ldd build/nextpnr-generic >/dev/null
        ccache --show-stats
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


class NextpnrImageBase(ImageBase):

    def dockerfile(self) -> str:
        stages = [
            f"FROM {self.base_image}",
            "ENV DEBIAN_FRONTEND=noninteractive",
            _runtime_env(),
            (
                "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                "    rm -rf /var/lib/apt/lists/*"
            ),
            _boost_iostreams_install(),
        ]
        if self.profile.name == "legacy-gcc9-py38-cmake":
            stages.append(_early_findboost_compat())
        stages.extend(
            [
                _toolchain_probe(),
                _clone_repository(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )
        return "\n\n".join(stages)


class NextpnrImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-nextpnr-ccache,target=/root/.cache/ccache bash /home/prepare.sh && rm -f /home/prepare.sh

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


class NextpnrTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return NextpnrImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return NextpnrImageDefault(self.get_profile(profile_name), task)


template = NextpnrTemplate()
