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


REPO = "riscv-software-src/riscv-isa-sim"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
LEGACY_FESVR_COMMIT = "f49618ca9d674ec7e596118f85027c4b503862ac"
RISCV_GCC_VERSION = "15.2.0-1"
RISCV_GCC_ARCHIVE = (
    f"xpack-riscv-none-elf-gcc-{RISCV_GCC_VERSION}-linux-x64.tar.gz"
)
RISCV_GCC_SHA256 = (
    "aaaa8060c914851a3e5ee1ba82cc3d6f80972f90638a05c6e823a37557a33758"
)
EXTRA_CANDIDATE_BASES = {
    "pr-685-base": "67ad8008d3f2b196831fc6ed02321c0db895659e",
    "pr-694-base": "9f0a62a6af2572977bce45409feed6144bfd8221",
}
PROFILES = {
    "gcc12-autotools-rv15": Profile(
        name="gcc12-autotools-rv15",
        image_name="hwe-riscv-isa-sim-gcc12-rv15:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc-12 g++-12 autoconf automake libtool pkg-config "
        "device-tree-compiler libfdt-dev libboost-dev libboost-regex-dev "
        "libboost-system-dev zlib1g-dev libexpat1-dev flex bison gawk bc "
        "python3 python3-dev python3-venv python3-pip procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CC=gcc-12 \
            CXX=g++-12 \
            RISCV=/opt/riscv \
            PATH=/opt/riscv/bin:$PATH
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
              suffix="${{tool##*riscv-none-elf-}}"; \
              ln -sf "$tool" "/usr/local/bin/riscv64-unknown-elf-$suffix"; \
              ln -sf "$tool" "/usr/local/bin/riscv32-unknown-elf-$suffix"; \
            done && \
            rm -f /tmp/{RISCV_GCC_ARCHIVE}
        """
    ).strip()


def _candidate_checkout_support() -> str:
    steps: list[str] = []
    for name, sha in EXTRA_CANDIDATE_BASES.items():
        steps.extend(
            [
                f"git fetch --no-tags origin {sha}",
                f"git update-ref refs/hwe/candidate-bases/{name} {sha}",
            ]
        )
    return " && \\\n             ".join(steps)


def _legacy_fesvr_install() -> str:
    return dedent(
        f"""
        RUN git clone --shared {WORKDIR} /tmp/riscv-isa-sim-legacy && \
            cd /tmp/riscv-isa-sim-legacy && \
            git checkout --detach {LEGACY_FESVR_COMMIT} && \
            mkdir build && \
            cd build && \
            ../configure --prefix=/opt/riscv-legacy CC=gcc-12 CXX=g++-12 && \
            make -j8 libfesvr.a \
              CXXFLAGS='-fPIC -Wall -Wno-unused -g -O2 -std=c++11 -include stdexcept -DPREFIX=\\\"/opt/riscv-legacy\\\"' && \
            mkdir -p /opt/riscv-legacy/include/fesvr \
              /opt/riscv-legacy/lib/pkgconfig && \
            cp -a ../fesvr/*.h /opt/riscv-legacy/include/fesvr/ && \
            cp -a libfesvr.a /opt/riscv-legacy/lib/ && \
            cp -a riscv-fesvr.pc /opt/riscv-legacy/lib/pkgconfig/ && \
            test -f /opt/riscv-legacy/lib/libfesvr.a && \
            test -f /opt/riscv-legacy/include/fesvr/htif.h && \
            rm -rf /tmp/riscv-isa-sim-legacy
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            gcc-12 --version && \
            g++-12 --version && \
            make --version && \
            autoconf --version && \
            dtc --version && \
            riscv-none-elf-gcc --version && \
            riscv64-unknown-elf-gcc --version && \
            pkg-config --modversion riscv-fesvr
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[riscv-isa-sim] prepare {base_commit}"
        rm -rf build-hwe
        mkdir build-hwe
        cd build-hwe

        configure_args=(--prefix=/opt/riscv)
        cxx=g++-12
        if [[ ! -f ../fesvr/fesvr.ac ]]; then
          configure_args+=(--with-fesvr=/opt/riscv-legacy)
          cxx="g++-12 -include stdexcept"
        fi

        ../configure "${{configure_args[@]}}" CC=gcc-12 CXX="$cxx"
        make -j8
        test -x ./spike
        test -x ./spike-dasm
        LD_LIBRARY_PATH="$PWD${{LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}}" \
          ./spike --help >/tmp/riscv-isa-sim-spike-help.txt 2>&1 || [[ $? -eq 1 ]]
        grep -qi usage /tmp/riscv-isa-sim-spike-help.txt
        LD_LIBRARY_PATH="$PWD${{LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}}" \
          ./spike-dasm </dev/null
        """
    ).strip()


class RiscvIsaSimImageBase(ImageBase):

    def dockerfile(self) -> str:
        clone = dedent(
            f"""
            RUN mkdir -p /workspace && \
                git clone https://github.com/{REPO}.git {self.workdir} && \
                cd {self.workdir} && \
                {_candidate_checkout_support()}
            """
        ).strip()
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "LABEL org.opencontainers.image.source=https://github.com/"
                f"{REPO}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    "RUN ln -sf /usr/bin/gcc-12 /usr/local/bin/gcc && \\\n"
                    "    ln -sf /usr/bin/g++-12 /usr/local/bin/g++ && \\\n"
                    "    ln -sf /usr/bin/gcc-12 /usr/local/bin/cc && \\\n"
                    "    ln -sf /usr/bin/g++-12 /usr/local/bin/c++"
                ),
                _riscv_toolchain_install(),
                clone,
                _legacy_fesvr_install(),
                "ENV PKG_CONFIG_PATH=/opt/riscv-legacy/lib/pkgconfig",
                _toolchain_probe(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class RiscvIsaSimImageDefault(ImageDefault):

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


class RiscvIsaSimTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return RiscvIsaSimImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return RiscvIsaSimImageDefault(self.get_profile(profile_name), task)


template = RiscvIsaSimTemplate()
