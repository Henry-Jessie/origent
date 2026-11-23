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


REPO = "stnolting/neorv32"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
GHDL_VERSION = "6.0.0"
GHDL_ARCHIVE = f"ghdl-mcode-{GHDL_VERSION}-ubuntu24.04-x86_64.tar.gz"
GHDL_SHA256 = "30d6a977b8456d140bbafecbbe64b1947a3d92eeae8f5e6d9f528a174f9566e7"
RISCV_GCC_VERSION = "15.2.0-1"
RISCV_GCC_ARCHIVE = (
    f"xpack-riscv-none-elf-gcc-{RISCV_GCC_VERSION}-linux-x64.tar.gz"
)
RISCV_GCC_SHA256 = (
    "aaaa8060c914851a3e5ee1ba82cc3d6f80972f90638a05c6e823a37557a33758"
)
PROFILES = {
    "ghdl6-riscv15": Profile(
        name="ghdl6-riscv15",
        image_name="hwe-neorv32-ghdl6-rv15:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 "
        "file findutils make gcc g++ python3 procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            PATH=/opt/ghdl/bin:/opt/riscv/bin:$PATH
        """
    ).strip()


def _toolchain_install() -> str:
    ghdl_url = (
        "https://github.com/ghdl/ghdl/releases/download/"
        f"v{GHDL_VERSION}/{GHDL_ARCHIVE}"
    )
    riscv_url = (
        "https://github.com/xpack-dev-tools/riscv-none-elf-gcc-xpack/"
        f"releases/download/v{RISCV_GCC_VERSION}/{RISCV_GCC_ARCHIVE}"
    )
    return dedent(
        f"""
        RUN wget -q {ghdl_url} -O /tmp/{GHDL_ARCHIVE} && \\
            echo "{GHDL_SHA256}  /tmp/{GHDL_ARCHIVE}" | sha256sum -c - && \\
            mkdir -p /opt/ghdl && \\
            tar -xzf /tmp/{GHDL_ARCHIVE} -C /opt/ghdl --strip-components=1 && \\
            wget -q {riscv_url} -O /tmp/{RISCV_GCC_ARCHIVE} && \\
            echo "{RISCV_GCC_SHA256}  /tmp/{RISCV_GCC_ARCHIVE}" | sha256sum -c - && \\
            mkdir -p /opt/riscv && \\
            tar -xzf /tmp/{RISCV_GCC_ARCHIVE} -C /opt/riscv --strip-components=1 && \\
            for tool in /opt/riscv/bin/riscv-none-elf-*; do \\
              ln -s "$tool" "/usr/local/bin/riscv32-unknown-elf-${{tool##*riscv-none-elf-}}"; \\
            done && \\
            rm -f /tmp/{GHDL_ARCHIVE} /tmp/{RISCV_GCC_ARCHIVE}
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN ghdl --version && \\
            riscv-none-elf-gcc --version && \\
            riscv32-unknown-elf-gcc --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[NEORV32] prepare {base_commit}"
        ghdl --version
        riscv-none-elf-gcc --version
        riscv32-unknown-elf-gcc --version

        if [[ -f sim/simple/ghdl.setup.sh ]]; then
          bash sim/simple/ghdl.setup.sh
          (
            cd sim/simple
            ghdl -m --work=neorv32 --workdir=build neorv32_tb_simple
          )
        elif [[ -f sim/ghdl.setup.sh ]]; then
          bash sim/ghdl.setup.sh
          (
            cd sim
            ghdl -m --work=neorv32 --workdir=build neorv32_tb
          )
        elif [[ -f sim/ghdl.sh ]]; then
          (
            cd sim
            mkdir -p build
            find ../rtl/core ../sim -type f -name '*.vhd' -exec \\
              ghdl -i --std=08 --workdir=build --ieee=standard \\
              --work=neorv32 {{}} \\;
            ghdl -m --work=neorv32 --workdir=build --std=08 neorv32_tb
          )
        else
          echo "[NEORV32] no supported GHDL flow at {base_commit}" >&2
          exit 20
        fi
        """
    ).strip()


class Neorv32ImageBase(ImageBase):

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
                _toolchain_install(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

class Neorv32ImageDefault(ImageDefault):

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
        prepare_script = self.task.prepare_script.strip()
        setup_script = prepare_script or _profile_setup_script(
            self.task.base_commit
        )
        body = "\n\n".join(
            [
                self.checkout_source_script(),
                setup_script.rstrip(),
                self.prepared_snapshot_script(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]

    def checkout_source_script(self) -> str:
        return "\n".join(
            [
                "#!/bin/bash",
                "set -euo pipefail",
                "",
                checkout_source_stage(
                    workdir=self.workdir,
                    base_commit=self.task.base_commit,
                ),
            ]
        )

    def prepared_snapshot_script(self) -> str:
        return prepared_snapshot_stage(
            workdir=self.workdir,
            base_commit_path=BASE_COMMIT_PATH,
        )


class Neorv32Template(RepoTemplate):
    repo = REPO
    language = "vhdl"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return Neorv32ImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return Neorv32ImageDefault(self.get_profile(profile_name), task)


template = Neorv32Template()
