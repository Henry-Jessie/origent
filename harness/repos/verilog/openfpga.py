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


REPO = "lnis-uofu/OpenFPGA"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
PROFILES = {
    "ubuntu22-gcc11-cmake": Profile(
        name="ubuntu22-gcc11-cmake",
        image_name="hwe-openfpga-ubuntu22-gcc11-cmake:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils procps less time "
        "make cmake ninja-build ccache gcc-11 g++-11 autoconf automake "
        "bison flex libfl-dev gawk gperf pkg-config perl texinfo expect rsync tree "
        "python3 python3-dev python3-venv python3-pip python3-setuptools python3-lxml "
        "swig tcl tcllib tcl8.6-dev libreadline-dev libncurses-dev "
        "libffi-dev zlib1g-dev libssl-dev libevent-dev libglib2.0-dev "
        "libcairo2-dev libfontconfig1-dev libx11-dev libxft-dev libxml++2.6-dev "
        "capnproto libcapnp-dev qtbase5-dev libxml2-utils "
        "iverilog verilator yosys graphviz"
    )


def _runtime_env() -> str:
    return dedent(
        rf"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LANG=C.UTF-8 \
            LC_ALL=C.UTF-8 \
            CC=gcc-11 \
            CXX=g++-11 \
            CXXFLAGS="-include limits" \
            OPENFPGA_PATH={WORKDIR} \
            PYTHON_EXEC=python3 \
            PATH=/opt/openfpga-venv/bin:$PATH \
            CMAKE_BUILD_PARALLEL_LEVEL=8 \
            MAKEFLAGS=-j8 \
            CCACHE_DIR=/opt/ccache \
            CCACHE_MAXSIZE=20G
        """
    ).strip()


def _python_environment() -> str:
    return dedent(
        r"""
        RUN python3 -m venv --system-site-packages /opt/openfpga-venv && \
            python -m pip install --no-cache-dir --upgrade \
              pip==25.2 setuptools==80.9.0 wheel==0.45.1 && \
            python -m pip install --no-cache-dir \
              envyaml==1.0.201125 humanize==3.1.0 coloredlogs==9.1 \
              pyverilog==1.3.0
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        r"""
        RUN git --version && \
            gcc-11 --version && \
            g++-11 --version && \
            cmake --version && \
            make --version && \
            ccache --version && \
            bison --version && \
            flex --version && \
            swig -version && \
            python --version && \
            printf 'puts [info patchlevel]\n' | tclsh && \
            iverilog -V && \
            vvp -V && \
            verilator --version && \
            yosys -V
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        rf"""
        echo "[OpenFPGA] prepare {base_commit}"
        test -f CMakeLists.txt

        rm -rf build
        cmake -S . -B build \
          -DCMAKE_BUILD_TYPE=Release \
          -DCMAKE_C_COMPILER=gcc-11 \
          -DCMAKE_CXX_COMPILER=g++-11 \
          -DCMAKE_C_COMPILER_LAUNCHER=ccache \
          -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
          -DENABLE_VPR_GRAPHICS=OFF \
          -DOPENFPGA_WITH_INSTALLER=OFF \
          -DOPENFPGA_INSTALL_DOC=OFF \
          -DOPENFPGA_WITH_YOSYS=OFF \
          -DOPENFPGA_WITH_YOSYS_PLUGIN=OFF \
          -DOPENFPGA_WITH_SLANG=OFF \
          -DOPENFPGA_WITH_SWIG=OFF \
          -DOPENFPGA_IPO_BUILD=off \
          -DVTR_IPO_BUILD=off \
          -DVTR_ENABLE_SERVER=OFF \
          -DWITH_ABC=OFF \
          -DVPR_ENABLE_INTERCHANGE=ON \
          -DVTR_ENABLE_CAPNPROTO=ON

        if cmake --build build --target openfpga -- -j8; then
          openfpga_shell=""
          for candidate in build/openfpga/openfpga openfpga/openfpga; do
            if [[ -x "$candidate" ]]; then
              openfpga_shell="$candidate"
              break
            fi
          done
          test -n "$openfpga_shell"
          "$openfpga_shell" --help >/tmp/openfpga-help.txt 2>&1 || true
          test -s /tmp/openfpga-help.txt
        elif cmake --build build --target vpr_shell -- -j8; then
          test -x vpr7_x2p/vpr/vpr_shell
          vpr7_x2p/vpr/vpr_shell --help >/tmp/vpr-shell-help.txt 2>&1 || true
          test -s /tmp/vpr-shell-help.txt
        else
          echo "[OpenFPGA] no historical shell target found" >&2
          exit 20
        fi
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git submodule deinit --all --force || true
        git checkout --force {base_commit}
        git clean -ffdqx

        if [[ -f .gitmodules ]]; then
          git submodule sync --recursive
          git submodule update --init --force --jobs 8
          if ! git submodule update --init --recursive --force --jobs 8; then
            echo "[OpenFPGA] warning: historical nested submodule metadata is incomplete" >&2
          fi
        fi

        find . -mindepth 2 -name .git -exec rm -rf {{}} +
        rm -rf .git
        git init -q
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -q -m "source baseline snapshot"
        """
    ).strip()


class OpenFpgaImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                dedent(
                    rf"""
                    RUN apt-get -o Acquire::Check-Date=false update && \
                        apt-get install -y --no-install-recommends {_base_os_packages()} && \
                        rm -rf /var/lib/apt/lists/*
                    """
                ).strip(),
                (
                    "RUN ln -sf /usr/bin/gcc-11 /usr/local/bin/gcc && \\\n"
                    "    ln -sf /usr/bin/g++-11 /usr/local/bin/g++ && \\\n"
                    "    ln -sf /usr/bin/gcc-11 /usr/local/bin/cc && \\\n"
                    "    ln -sf /usr/bin/g++-11 /usr/local/bin/c++ && \\\n"
                    "    mkdir -p /opt/ccache"
                ),
                _python_environment(),
                _toolchain_probe(),
                dedent(
                    rf"""
                    RUN mkdir -p /workspace && \
                        git clone https://github.com/{REPO}.git {self.workdir} && \
                        git -C {self.workdir} fetch --force --tags origin && \
                        git -C {self.workdir} submodule update \
                          --init --recursive --jobs 8
                    """
                ).strip(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class OpenFpgaImageDefault(ImageDefault):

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


class OpenFpgaTemplate(RepoTemplate):
    repo = REPO
    language = "verilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return OpenFpgaImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return OpenFpgaImageDefault(self.get_profile(profile_name), task)


template = OpenFpgaTemplate()
