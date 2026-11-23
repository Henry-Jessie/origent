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


REPO = "FreeRTOS/FreeRTOS-Kernel"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
PROFILES = {
    "host-cross-gcc11": Profile(
        name="host-cross-gcc11",
        image_name="hwe-freertos-kernel-host-cross-gcc11:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc g++ clang cmake ninja-build ccache pkg-config "
        "autoconf automake libtool libtool-bin bison flex gawk "
        "python3 python3-dev python3-venv python3-pip python3-setuptools "
        "python3-wheel ruby lcov cflow doxygen unifdef cppcheck "
        "libcmocka-dev libc6-dev libpthread-stubs0-dev "
        "gcc-arm-none-eabi binutils-arm-none-eabi "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf "
        "gdb-multiarch qemu-system-arm qemu-system-misc "
        "strace valgrind expect procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            LC_ALL=C.UTF-8 \\
            LANG=C.UTF-8 \\
            CMAKE_GENERATOR=Ninja
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc --version && \\
            g++ --version && \\
            clang --version && \\
            cmake --version && \\
            ninja --version && \\
            python3 --version && \\
            ruby --version && \\
            arm-none-eabi-gcc --version && \\
            riscv64-unknown-elf-gcc --version && \\
            qemu-system-arm --version && \\
            qemu-system-riscv32 --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[FreeRTOS-Kernel] verify source and durable toolchains at {base_commit}"
        test -f tasks.c
        test -f queue.c
        test -f list.c
        test -f include/FreeRTOS.h
        test -d portable/GCC

        # Do not impose a generated project on case workers.  Historical branches
        # alternate between direct-source integration and top-level CMake, and
        # each real application supplies its own FreeRTOSConfig.h and port choice.
        mkdir -p /opt/repoenv
        printf '%s\n' host-cross-gcc11 > /opt/repoenv/profile.txt
        git --version
        gcc --version
        cmake --version
        arm-none-eabi-gcc --version
        riscv64-unknown-elf-gcc --version
        qemu-system-arm --version
        qemu-system-riscv32 --version
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        git clean -ffdx

        # The selected candidate set changes only files owned by this repository.
        # Its optional partner/community port gitlinks are intentionally left
        # uninitialised; a future profile must opt in if a selected case needs one.
        rm -rf .git
        git init --quiet
        git config user.email setup@local.invalid
        git config user.name env-builder
        git config gc.auto 0
        git add -A -- .
        git commit --quiet -m "source baseline snapshot"
        """
    ).strip()


class FreeRTOSKernelImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    "    apt-get install -y --no-install-recommends "
                    f"{_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    "    apt-get install -y --no-install-recommends "
                    "picolibc-riscv64-unknown-elf && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    "RUN ln -s /usr/lib/picolibc/riscv64-unknown-elf "
                    "/usr/riscv64-unknown-elf && \\\n"
                    "    printf '#include <string.h>\\n' | "
                    "riscv64-unknown-elf-gcc -march=rv32imac -mabi=ilp32 "
                    "-x c -c -o /tmp/riscv-picolibc-probe.o - && \\\n"
                    "    rm -f /tmp/riscv-picolibc-probe.o"
                ),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace /opt/repoenv && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    "    printf '%s\\n' host-cross-gcc11 > /opt/repoenv/profile.txt"
                ),
                (
                    'LABEL org.opencontainers.image.source="https://github.com/'
                    f'{REPO}" hwe.repo="{REPO}" hwe.profile="host-cross-gcc11"'
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class FreeRTOSKernelImageDefault(ImageDefault):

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
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class FreeRTOSKernelTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return FreeRTOSKernelImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return FreeRTOSKernelImageDefault(self.get_profile(profile_name), task)


template = FreeRTOSKernelTemplate()
