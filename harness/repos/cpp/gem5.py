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


REPO = "gem5/gem5"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
PROFILES = {
    "gcc11-scons": Profile(
        name="gcc11-scons",
        image_name="hwe-gem5-gcc11-scons:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils procps less gdb "
        "build-essential gcc-11 g++-11 m4 scons cmake ninja-build ccache "
        "pkg-config python3 python3-dev python3-venv python3-pip "
        "python3-pydot python3-pytest python3-tk "
        "zlib1g zlib1g-dev libprotobuf-dev protobuf-compiler libprotoc-dev "
        "libgoogle-perftools-dev libboost-all-dev libhdf5-serial-dev "
        "libpng-dev libelf-dev libcapstone-dev "
        "gcc-riscv64-linux-gnu g++-riscv64-linux-gnu "
        "gcc-aarch64-linux-gnu g++-aarch64-linux-gnu"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CC=gcc-11 \
            CXX=g++-11 \
            PYTHONUNBUFFERED=1
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            gcc-11 --version && \
            g++-11 --version && \
            scons --version && \
            python3 --version && \
            cmake --version && \
            riscv64-linux-gnu-gcc --version && \
            aarch64-linux-gnu-gcc --version && \
            protoc --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        if [[ ! -f SConstruct ]]; then
          echo "[gem5] expected SConstruct at {base_commit}" >&2
          exit 20
        fi

        scons -j8 build/ALL/base/bitunion.test.opt
        test -x build/ALL/base/bitunion.test.opt
        build/ALL/base/bitunion.test.opt --gtest_list_tests >/tmp/gem5-gtests.txt
        grep -q 'BitUnion' /tmp/gem5-gtests.txt
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        git clean -ffdqx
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
        """
    ).strip()


class Gem5ImageBase(ImageBase):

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
                (
                    "RUN ln -sf /usr/bin/gcc-11 /usr/local/bin/gcc && \\\n"
                    "    ln -sf /usr/bin/g++-11 /usr/local/bin/g++ && \\\n"
                    "    ln -sf /usr/bin/gcc-11 /usr/local/bin/cc && \\\n"
                    "    ln -sf /usr/bin/g++-11 /usr/local/bin/c++"
                ),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone --no-single-branch https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} fetch --force origin \\\n"
                    "      '+refs/heads/*:refs/remotes/origin/*'"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class Gem5ImageDefault(ImageDefault):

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


class Gem5Template(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return Gem5ImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return Gem5ImageDefault(self.get_profile(profile_name), task)


template = Gem5Template()
