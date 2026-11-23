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


REPO = "LekKit/RVVM"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
PROFILES = {
    "host-gcc11": Profile(
        name="host-gcc11",
        image_name="hwe-rvvm-host-gcc11:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc g++ clang cmake ninja-build pkg-config binutils "
        "gdb valgrind strace ltrace python3 python3-pip "
        "libx11-dev libxext-dev libxcb1-dev "
        "libwayland-dev libxkbcommon-dev wayland-protocols "
        "libsdl2-dev libasound2-dev zlib1g-dev "
        "gcc-riscv64-linux-gnu binutils-riscv64-linux-gnu "
        "libc6-dev-riscv64-cross gcc-riscv64-unknown-elf "
        "binutils-riscv64-unknown-elf qemu-user device-tree-compiler "
        "iproute2 iputils-ping netcat-openbsd socat procps less xxd"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LC_ALL=C.UTF-8 \
            LANG=C.UTF-8
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            gcc --version && \
            clang --version && \
            make --version && \
            cmake --version && \
            ninja --version && \
            pkg-config --version && \
            python3 --version && \
            riscv64-linux-gnu-gcc --version && \
            riscv64-unknown-elf-gcc --version && \
            qemu-riscv64 --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[RVVM] prepare host build at {base_commit}"
        test -f Makefile

        # The legacy Makefile ignores BUILDDIR and writes release.<os>.<arch>;
        # the overhauled Makefile honors BUILDDIR. Unknown USE_* assignments are
        # harmless in epochs that predate them.
        rm -rf build release.* debug.*
        make -j8 BUILDDIR=build USE_FB=0 USE_GUI=0 USE_NET=0

        binary="$(find . -maxdepth 2 -type f -perm -111 \
          -name 'rvvm*' -print -quit)"
        if [[ -z "$binary" ]]; then
          echo "[RVVM] host executable not found after make" >&2
          find . -maxdepth 2 -type f -print >&2 || true
          exit 20
        fi
        file "$binary"
        "$binary" --help >/tmp/rvvm-help.txt 2>&1 || true
        test -s /tmp/rvvm-help.txt
        """
    ).strip()


class RVVMImageBase(ImageBase):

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
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} config gc.auto 0"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class RVVMImageDefault(ImageDefault):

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
                "#!/usr/bin/env bash\nset -euo pipefail",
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


class RVVMTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return RVVMImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return RVVMImageDefault(self.get_profile(profile_name), task)


template = RVVMTemplate()
