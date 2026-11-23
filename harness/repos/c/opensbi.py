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


REPO = "riscv-software-src/opensbi"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
PROFILES = {
    "riscv-gcc10-qemu6": Profile(
        name="riscv-gcc10-qemu6",
        image_name="hwe-opensbi-riscv-gcc10-qemu6:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl jq patch diffutils file findutils "
        "make gcc g++ binutils bc bison flex device-tree-compiler "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf "
        "gdb-multiarch qemu-system-misc python3 python3-pip "
        "expect procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LC_ALL=C.UTF-8 \
            LANG=C.UTF-8 \
            PATH=/opt/opensbi-toolchain/bin:$PATH \
            CROSS_COMPILE=riscv64-unknown-elf-
        """
    ).strip()


def _compat_gcc_wrapper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail
        exec /usr/bin/riscv64-unknown-elf-gcc \
          -ffreestanding -Wno-address-of-packed-member "$@"
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            make --version && \
            gcc --version && \
            riscv64-unknown-elf-gcc --version && \
            riscv64-unknown-elf-ld --version && \
            qemu-system-riscv64 --version && \
            qemu-system-riscv32 --version && \
            dtc --version && \
            python3 --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[OpenSBI] prepare RISC-V firmware build at {base_commit}"
        test -f Makefile
        riscv64-unknown-elf-gcc --version

        if [[ -d platform/qemu/virt ]]; then
          make -j8 PLATFORM=qemu/virt
          test -f build/platform/qemu/virt/firmware/fw_payload.elf
          firmware=build/platform/qemu/virt/firmware/fw_payload.elf
        elif [[ -d plat/qemu/virt ]]; then
          make -j8 PLAT=qemu/virt
          test -f build/plat/qemu/virt/blob/fw_payload.elf
          firmware=build/plat/qemu/virt/blob/fw_payload.elf
        else
          echo "[OpenSBI] unsupported historical QEMU virt layout" >&2
          exit 20
        fi

        test -f build/lib/libsbi.a
        file build/lib/libsbi.a "$firmware"
        """
    ).strip()


class OpenSBIImageBase(ImageBase):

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
                    "COPY riscv64-unknown-elf-gcc "
                    "/opt/opensbi-toolchain/bin/riscv64-unknown-elf-gcc"
                ),
                (
                    "RUN chmod 0755 "
                    "/opt/opensbi-toolchain/bin/riscv64-unknown-elf-gcc"
                ),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [
            FileSpec("riscv64-unknown-elf-gcc", _compat_gcc_wrapper() + "\n")
        ]


class OpenSBIImageDefault(ImageDefault):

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


class OpenSBITemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return OpenSBIImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return OpenSBIImageDefault(self.get_profile(profile_name), task)


template = OpenSBITemplate()
