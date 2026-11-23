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


REPO = "openhwgroup/cv32e40p"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
VERILATOR_VERSION = "5.050"
VERILATOR_COMMIT = "848d926ebd4addacacd294dc84e35d9d4ae8078c"
RISCV_GCC_VERSION = "15.2.0-1"
RISCV_GCC_ARCHIVE = (
    f"xpack-riscv-none-elf-gcc-{RISCV_GCC_VERSION}-linux-x64.tar.gz"
)
RISCV_GCC_SHA256 = (
    "aaaa8060c914851a3e5ee1ba82cc3d6f80972f90638a05c6e823a37557a33758"
)
PROFILES = {
    "verilator5-riscv15": Profile(
        name="verilator5-riscv15",
        image_name="hwe-cv32e40p-verilator5-rv15:v2",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc g++ autoconf automake libtool flex bison help2man "
        "perl python3 python3-dev python3-venv python3-pip python3-git "
        "ccache pkg-config cmake ninja-build verilator iverilog yosys ripgrep "
        "zlib1g-dev libfl-dev gdb-multiarch procps less"
    )


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PATH=/opt/verilator-{VERILATOR_VERSION}/bin:/opt/riscv/bin:$PATH \\
            RISCV=/opt/riscv \\
            RISCV_PREFIX=riscv32-unknown-elf- \\
            NUM_JOBS=8
        """
    ).strip()


def _verilator_install() -> str:
    return dedent(
        f"""
        RUN git clone --filter=blob:none --no-checkout \\
              https://github.com/verilator/verilator.git /tmp/verilator && \\
            git -C /tmp/verilator checkout --detach {VERILATOR_COMMIT} && \\
            cd /tmp/verilator && \\
            autoconf && \\
            ./configure --prefix=/opt/verilator-{VERILATOR_VERSION} && \\
            make -j8 && \\
            make install && \\
            rm -rf /tmp/verilator
        """
    ).strip()


def _riscv_toolchain_install() -> str:
    url = (
        "https://github.com/xpack-dev-tools/riscv-none-elf-gcc-xpack/"
        f"releases/download/v{RISCV_GCC_VERSION}/{RISCV_GCC_ARCHIVE}"
    )
    return dedent(
        f"""
        RUN wget -q {url} -O /tmp/{RISCV_GCC_ARCHIVE} && \\
            echo "{RISCV_GCC_SHA256}  /tmp/{RISCV_GCC_ARCHIVE}" | sha256sum -c - && \\
            mkdir -p /opt/riscv && \\
            tar -xzf /tmp/{RISCV_GCC_ARCHIVE} -C /opt/riscv --strip-components=1 && \\
            for tool in /opt/riscv/bin/riscv-none-elf-*; do \\
              ln -s "$tool" "/usr/local/bin/riscv32-unknown-elf-${{tool##*riscv-none-elf-}}"; \\
            done && \\
            rm -f /tmp/{RISCV_GCC_ARCHIVE}
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc --version && \\
            g++ --version && \\
            verilator --version && \\
            iverilog -V && \\
            yosys -V && \\
            riscv-none-elf-gcc --version && \\
            riscv32-unknown-elf-gcc --version && \\
            python3 --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[cv32e40p] prepare {base_commit}"
        verilator --version
        iverilog -V
        yosys -V
        riscv-none-elf-gcc --version
        riscv32-unknown-elf-gcc --version

        cat > /tmp/hwe_fpnew_pkg.sv <<'EOF'
        package fpnew_pkg;
          parameter int unsigned OP_BITS = 4;
          parameter int unsigned FP_FORMAT_BITS = 3;
          parameter int unsigned INT_FORMAT_BITS = 2;
        endpackage
        EOF

        if [[ -f rtl/riscv_compressed_decoder.sv ]]; then
          verilator --lint-only -Wno-fatal \\
            --top-module riscv_compressed_decoder \\
            -Irtl/include \\
            /tmp/hwe_fpnew_pkg.sv \\
            rtl/include/riscv_defines.sv \\
            rtl/riscv_compressed_decoder.sv
        elif [[ -f rtl/cv32e40p_compressed_decoder.sv ]]; then
          package_files=()
          for package_file in \\
            rtl/include/cv32e40p_apu_core_pkg.sv \\
            rtl/include/cv32e40p_fpu_pkg.sv \\
            rtl/include/cv32e40p_pkg.sv; do
            if [[ -f "$package_file" ]]; then
              package_files+=("$package_file")
            fi
          done
          verilator --lint-only -Wno-fatal \\
            --top-module cv32e40p_compressed_decoder \\
            -Irtl/include \\
            /tmp/hwe_fpnew_pkg.sv \\
            "${{package_files[@]}}" \\
            rtl/cv32e40p_compressed_decoder.sv
        else
          echo "[cv32e40p] no supported compressed decoder at {base_commit}" >&2
          exit 20
        fi
        """
    ).strip()


class Cv32e40pImageBase(ImageBase):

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
                _verilator_install(),
                _riscv_toolchain_install(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class Cv32e40pImageDefault(ImageDefault):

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
                "#!/usr/bin/env bash\nset -euo pipefail\n\n"
                + checkout_source_stage(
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


class Cv32e40pTemplate(RepoTemplate):
    repo = REPO
    language = "systemverilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return Cv32e40pImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return Cv32e40pImageDefault(self.get_profile(profile_name), task)


template = Cv32e40pTemplate()
