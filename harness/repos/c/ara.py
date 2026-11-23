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


REPO = "pulp-platform/ara"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
BENDER_VERSION = "0.27.3"
BENDER_ARCHIVE = (
    f"bender-{BENDER_VERSION}-x86_64-linux-gnu-ubuntu22.04.tar.gz"
)
BENDER_SHA256 = (
    "2f32e5da57c0e1af430003daba89731add455afec329c155ff37220a30d51825"
)
RISCV_GCC_VERSION = "15.2.0-1"
RISCV_GCC_ARCHIVE = (
    f"xpack-riscv-none-elf-gcc-{RISCV_GCC_VERSION}-linux-x64.tar.gz"
)
RISCV_GCC_SHA256 = (
    "aaaa8060c914851a3e5ee1ba82cc3d6f80972f90638a05c6e823a37557a33758"
)
VERILATOR_RELEASES = {
    "legacy-submodules-vlt4": (
        "4.214",
        "e14c7f6ffb00a6746ae2a8ea0424e90a1a30067e8ae4c96b8c42689ca1ca0b1f",
    ),
    "modern-bender-vlt5": (
        "5.012",
        "db19a7d7615b37d9108654e757427e4c3f44e6e973ed40dd5e0e80cc6beb8467",
    ),
}
PROFILES = {
    "legacy-submodules-vlt4": Profile(
        name="legacy-submodules-vlt4",
        image_name="hwe-ara-legacy-submodules-vlt4214:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
    "modern-bender-vlt5": Profile(
        name="modern-bender-vlt5",
        image_name="hwe-ara-modern-bender-vlt5012:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils "
        "unzip zip tar gzip bzip2 file findutils rsync time "
        "make gcc g++ clang autoconf automake libtool flex bison help2man "
        "perl python3 python3-venv python3-pip "
        "cmake ninja-build ccache pkg-config llvm "
        "libfl-dev libelf-dev zlib1g-dev libmpc-dev libgmp-dev libmpfr-dev "
        "device-tree-compiler iverilog "
        "numactl procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            VERILATOR_ROOT=/opt/verilator \
            PATH=/opt/verilator/bin:/opt/riscv/bin:/opt/bender:$PATH
        """
    ).strip()


def _bender_install() -> str:
    url = (
        "https://github.com/pulp-platform/bender/releases/download/"
        f"v{BENDER_VERSION}/{BENDER_ARCHIVE}"
    )
    return dedent(
        f"""
        RUN wget -q {url} -O /tmp/{BENDER_ARCHIVE} && \
            echo "{BENDER_SHA256}  /tmp/{BENDER_ARCHIVE}" | sha256sum -c - && \
            mkdir -p /opt/bender && \
            tar -xzf /tmp/{BENDER_ARCHIVE} -C /opt/bender && \
            rm -f /tmp/{BENDER_ARCHIVE} && \
            /opt/bender/bender --version
        """
    ).strip()


def _riscv_toolchain_install() -> str:
    url = (
        "https://github.com/xpack-dev-tools/riscv-none-elf-gcc-xpack/"
        f"releases/download/v{RISCV_GCC_VERSION}/{RISCV_GCC_ARCHIVE}"
    )
    return dedent(
        f"""
        RUN wget -q {url} -O /tmp/{RISCV_GCC_ARCHIVE} && \
            echo "{RISCV_GCC_SHA256}  /tmp/{RISCV_GCC_ARCHIVE}" | sha256sum -c - && \
            mkdir -p /opt/riscv && \
            tar -xzf /tmp/{RISCV_GCC_ARCHIVE} -C /opt/riscv --strip-components=1 && \
            for tool in /opt/riscv/bin/riscv-none-elf-*; do \
              alias="/opt/riscv/bin/riscv64-unknown-elf-${{tool##*riscv-none-elf-}}"; \
              ln -sfn "$tool" "$alias"; \
              ln -sfn "$tool" "/usr/local/bin/riscv64-unknown-elf-${{tool##*riscv-none-elf-}}"; \
            done && \
            rm -f /tmp/{RISCV_GCC_ARCHIVE} && \
            riscv-none-elf-gcc --version && \
            riscv64-unknown-elf-gcc --version
        """
    ).strip()


def _verilator_install(profile_name: str) -> str:
    version, checksum = VERILATOR_RELEASES[profile_name]
    archive = f"verilator-{version}.tar.gz"
    return dedent(
        f"""
        RUN wget -q \
              https://github.com/verilator/verilator/archive/refs/tags/v{version}.tar.gz \
              -O /tmp/{archive} && \
            echo "{checksum}  /tmp/{archive}" | sha256sum -c - && \
            mkdir -p /tmp/verilator-src && \
            tar -xzf /tmp/{archive} -C /tmp/verilator-src --strip-components=1 && \
            cd /tmp/verilator-src && \
            autoconf && \
            ./configure --prefix=/opt/verilator && \
            make -j8 && \
            make install && \
            rm -rf /tmp/{archive} /tmp/verilator-src && \
            verilator --version
        """
    ).strip()


def _toolchain_probe(profile_name: str) -> str:
    version, _ = VERILATOR_RELEASES[profile_name]
    return dedent(
        f"""
        RUN git --version && \
            python3 --version && \
            gcc --version && \
            g++ --version && \
            clang --version && \
            make --version && \
            cmake --version && \
            iverilog -V && \
            bender --version && \
            riscv-none-elf-gcc --version && \
            riscv64-unknown-elf-gcc --version && \
            test -x /opt/verilator/bin/verilator_includer && \
            verilator --version | grep -F "Verilator {version}"
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    common = dedent(
        f"""
        echo "[Ara] prepare {profile_name} at {base_commit}"
        test -f Bender.yml
        test -f hardware/Makefile
        bender --version
        verilator --version
        riscv-none-elf-gcc --version

        mkdir -p install
        ln -sfn /opt/riscv install/riscv-gcc
        ln -sfn /opt/verilator install/verilator
        ln -sfn /opt/bender/bender hardware/bender
        """
    ).strip()
    if profile_name == "legacy-submodules-vlt4":
        dependency_setup = dedent(
            """
            test -d hardware/deps/axi
            test -d hardware/deps/cva6
            test -x hardware/bender
            if [[ -f hardware/patches/0001-tech-cells-generic-sram.patch ]]; then
              patch --directory=hardware/deps/tech_cells_generic \
                --strip=1 --forward --batch \
                < hardware/patches/0001-tech-cells-generic-sram.patch
            fi
            if [[ -f hardware/patches/0002-cva6-cache-size.patch ]]; then
              patch --directory=hardware/deps/cva6 \
                --strip=1 --forward --batch \
                < hardware/patches/0002-cva6-cache-size.patch
            fi
            (
              cd hardware
              ./bender script verilator \
                -t rtl -t ara_test -t cva6_test -t verilator \
                --define NR_LANES=2 --define VLEN=4096 \
                --define RVV_ARIANE=1 > /tmp/ara-verilator.f
            )
            test -s /tmp/ara-verilator.f
            """
        ).strip()
    else:
        dependency_setup = dedent(
            """
            make -C hardware checkout
            test -d hardware/deps/axi
            test -d hardware/deps/cva6
            test -x hardware/bender
            (
              cd hardware
              ./bender script verilator \
                -t rtl -t cv64a6_imafdcv_sv39 \
                -t tech_cells_generic_include_tc_sram \
                -t tech_cells_generic_include_tc_clk \
                -t ara_test -t cva6_test -t verilator \
                --define NR_LANES=2 --define VLEN=4096 \
                --define ARIANE_ACCELERATOR_PORT=1 \
                --define COMMON_CELLS_ASSERTS_OFF > /tmp/ara-verilator.f
            )
            test -s /tmp/ara-verilator.f
            """
        ).strip()
    return "\n\n".join([common, dependency_setup])


class AraImageBase(ImageBase):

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
                _bender_install(),
                _riscv_toolchain_install(),
                _verilator_install(self.profile.name),
                (
                    "RUN ln -sfn /opt/verilator/share/verilator/include "
                    "/opt/verilator/include && \\\n"
                    "    ln -sfn /opt/verilator/share/verilator/bin/verilator_includer "
                    "/opt/verilator/bin/verilator_includer"
                ),
                'ENV VERILATOR_TEST_FLAGS="-Wno-fatal"',
                _toolchain_probe(self.profile.name),
                (
                    "RUN mkdir -p /workspace /opt/repoenv /opt/riscv-llvm/bin && \\\n"
                    "    ln -s /usr/bin/llvm-objdump /opt/riscv-llvm/bin/llvm-objdump && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    mkdir -p {self.workdir}/install && \\\n"
                    f"    ln -s /opt/riscv {self.workdir}/install/riscv-gcc && \\\n"
                    f"    ln -s /opt/riscv-llvm {self.workdir}/install/riscv-llvm && \\\n"
                    f"    ln -s /opt/verilator {self.workdir}/install/verilator"
                ),
                f'LABEL org.hwe-bench.profile="{self.profile.name}"',
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class AraImageDefault(ImageDefault):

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
            self.profile.name,
            self.task.base_commit,
        )
        stages = ["#!/usr/bin/env bash\nset -euo pipefail"]
        if self.profile.name == "legacy-submodules-vlt4":
            stages.append(
                dedent(
                    f"""
                    cd {self.workdir}
                    git checkout --force {self.task.base_commit}
                    git submodule sync --recursive
                    git submodule update --init --recursive --checkout -- hardware/deps
                    test -d hardware/deps/axi
                    test -d hardware/deps/cva6

                    rm -rf /tmp/ara-legacy-hardware-deps
                    mkdir -p /tmp/ara-legacy-hardware-deps
                    rsync -a --exclude=.git hardware/deps/ /tmp/ara-legacy-hardware-deps/
                    git submodule deinit --force -- hardware/deps
                    """
                ).strip()
            )
        stages.append(
            checkout_source_stage(
                workdir=self.workdir,
                base_commit=self.task.base_commit,
            )
        )
        if self.profile.name == "legacy-submodules-vlt4":
            stages.append(
                dedent(
                    f"""
                    cd {self.workdir}
                    mkdir -p hardware/deps
                    rsync -a /tmp/ara-legacy-hardware-deps/ hardware/deps/
                    rm -rf /tmp/ara-legacy-hardware-deps
                    test -d hardware/deps/axi
                    test -d hardware/deps/cva6
                    test ! -e hardware/deps/axi/.git
                    test ! -e hardware/deps/cva6/.git
                    """
                ).strip()
            )
        stages.extend(
            [
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        body = "\n\n".join(stages)
        return [FileSpec("prepare.sh", body + "\n")]


class AraTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return AraImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return AraImageDefault(self.get_profile(profile_name), task)


template = AraTemplate()
