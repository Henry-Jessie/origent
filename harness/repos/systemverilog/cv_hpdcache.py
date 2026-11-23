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


REPO = "openhwgroup/cv-hpdcache"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
VERILATOR_VERSION = "v5.028"
SYSTEMC_VERSION = "3.0.1"
SCV_VERSION = "2.0.1"

PROFILES = {
    "gcc13-verilator5028-systemc301": Profile(
        name="gcc13-verilator5028-systemc301",
        image_name="hwe-cv-hpdcache-gcc13-vlt5028:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip zip "
        "tar gzip bzip2 file findutils coreutils sed gawk make gcc-13 g++-13 "
        "autoconf automake libtool flex bison help2man ccache mold numactl "
        "pkg-config perl python3 python3-dev python3-venv python3-pip cmake "
        "ninja-build libfl-dev zlib1g-dev liblz4-dev iverilog procps less time"
    )


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            CC=gcc-13 \\
            CXX=g++-13 \\
            HPDCACHE_DIR={WORKDIR} \\
            SYSTEMC_HOME=/opt/systemc-{SYSTEMC_VERSION} \\
            SYSTEMC_INCLUDE=/opt/systemc-{SYSTEMC_VERSION}/include \\
            SYSTEMC_LIBDIR=/opt/systemc-{SYSTEMC_VERSION}/lib-linux64 \\
            SCV_HOME=/opt/scv-{SCV_VERSION} \\
            VERILATOR_ROOT=/opt/verilator-{VERILATOR_VERSION} \\
            PATH=/opt/hwe-venv/bin:/opt/verilator-{VERILATOR_VERSION}/bin:$PATH \\
            LD_LIBRARY_PATH=/opt/systemc-{SYSTEMC_VERSION}/lib-linux64
        """
    ).strip()


def _systemc_install() -> str:
    # The upstream 3.0.1 tag archive omits this documentation file even though
    # its generated docs/Makefile requires it; an empty copy unblocks the
    # repository's otherwise-unmodified pinned build.
    return dedent(
        f"""
        RUN mkdir -p /opt/src && \\
            curl -fsSL \\
              https://github.com/accellera-official/systemc/archive/refs/tags/{SYSTEMC_VERSION}.tar.gz \\
              -o /opt/src/systemc-{SYSTEMC_VERSION}.tar.gz && \\
            tar -xzf /opt/src/systemc-{SYSTEMC_VERSION}.tar.gz -C /opt/src && \\
            cd /opt/src/systemc-{SYSTEMC_VERSION} && \\
            touch docs/DEVELOPMENT.md && \\
            ./configure --prefix=/opt/systemc-{SYSTEMC_VERSION} CC=gcc-13 CXX=g++-13 && \\
            make -j8 && \\
            make install && \\
            curl -fsSL \\
              https://www.accellera.org/images/downloads/standards/systemc/scv-{SCV_VERSION}.tar.gz \\
              -o /opt/src/scv-{SCV_VERSION}.tar.gz && \\
            tar -xzf /opt/src/scv-{SCV_VERSION}.tar.gz -C /opt/src && \\
            cd /opt/src/scv-{SCV_VERSION} && \\
            ./configure --prefix=/opt/systemc-{SYSTEMC_VERSION} \\
              --with-systemc=/opt/systemc-{SYSTEMC_VERSION} \\
              CC=gcc-13 CXX=g++-13 && \\
            make -j8 && \\
            make install && \\
            rm -rf /opt/src/systemc-{SYSTEMC_VERSION} \\
              /opt/src/systemc-{SYSTEMC_VERSION}.tar.gz \\
              /opt/src/scv-{SCV_VERSION} \\
              /opt/src/scv-{SCV_VERSION}.tar.gz
        """
    ).strip()


def _verilator_install() -> str:
    return dedent(
        f"""
        RUN git clone --depth 1 --branch {VERILATOR_VERSION} \\
              https://github.com/verilator/verilator.git \\
              /opt/verilator-{VERILATOR_VERSION} && \\
            cd /opt/verilator-{VERILATOR_VERSION} && \\
            autoconf && \\
            ./configure CC=gcc-13 CXX=g++-13 && \\
            make -j8 && \\
            rm -rf src/obj_dbg src/obj_opt
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        f"""
        RUN git --version && \\
            gcc-13 --version && \\
            g++-13 --version && \\
            verilator --version && \\
            iverilog -V && \\
            test -f /opt/systemc-{SYSTEMC_VERSION}/include/systemc && \\
            test -f /opt/systemc-{SYSTEMC_VERSION}/lib-linux64/libsystemc.so && \\
            test -f /opt/systemc-{SYSTEMC_VERSION}/lib-linux64/libscv.so && \\
            python3 --version && \\
            perl --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[cv-hpdcache] prepare {base_commit}"
        verilator --version
        test -f rtl/hpdcache.Flist
        if [[ -f rtl/tb/Makefile ]]; then
            make -s -C rtl/tb help >/tmp/cv-hpdcache-make-help.txt
            test -s /tmp/cv-hpdcache-make-help.txt
            rm -f /tmp/cv-hpdcache-make-help.txt
        fi
        """
    ).strip()


class CvHpdcacheImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    "RUN ln -sf /usr/bin/gcc-13 /usr/local/bin/gcc && \\\n"
                    "    ln -sf /usr/bin/g++-13 /usr/local/bin/g++ && \\\n"
                    "    ln -sf /usr/bin/gcc-13 /usr/local/bin/cc && \\\n"
                    "    ln -sf /usr/bin/g++-13 /usr/local/bin/c++"
                ),
                _systemc_install(),
                _verilator_install(),
                (
                    "RUN python3 -m venv /opt/hwe-venv && \\\n"
                    "    /opt/hwe-venv/bin/pip install --no-cache-dir hjson mako"
                ),
                _runtime_env(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} config --global --add safe.directory {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class CvHpdcacheImageDefault(ImageDefault):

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


class CvHpdcacheTemplate(RepoTemplate):
    repo = REPO
    language = "systemverilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return CvHpdcacheImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return CvHpdcacheImageDefault(self.get_profile(profile_name), task)


template = CvHpdcacheTemplate()
