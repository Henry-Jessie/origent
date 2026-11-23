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


REPO = "f4pga/f4pga-arch-defs"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
YOSYS_COMMIT = "990c9b8e11446a306ea577ab8154e0cad155c4d1"
# Transitional SymbiFlow synthesis interface: synth_xilinx -vpr together
# with -abc9 and -iopad. Neither Jammy's 0.9 nor the later pin has all three.
YOSYS_VPR_COMMIT = "1937091f622a37d8050e5cc1e7c486707fd90b2f"
VTR_COMMIT = "c012f19d3b892e5680a73311f4645b4236044850"

# PR 3411 is based on the retained gsoc-2023-dsp branch rather than main.
# A normal clone currently fetches that branch, and the base-image build checks
# the exact object so a future upstream ref change fails early and visibly.
HISTORICAL_BRANCH = "gsoc-2023-dsp"
HISTORICAL_BASE_COMMIT = "9246329c9ca49e1e19ecae51506f0af138a5243a"

PROFILES = {
    "ubuntu22-py310-hdl": Profile(
        name="ubuntu22-py310-hdl",
        image_name="hwe-f4pga-arch-defs-ubuntu22-py310-hdl:v2",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils time "
        "make cmake ninja-build gcc g++ gawk pkg-config bison flex swig cython3 "
        "autoconf automake libtool libfl-dev "
        "python3 python-is-python3 python3-dev python3-venv python3-pip "
        "python3-setuptools python3-wheel python3-yaml python3-numpy "
        "python3-scipy python3-lxml python3-pytest python3-git "
        "python3-intervaltree python3-ply python3-simplejson python3-jinja2 "
        "libxml2-utils xsltproc libxml2-dev libxslt1-dev libffi-dev "
        "libreadline-dev tcl-dev zlib1g-dev uuid-dev libusb-1.0-0-dev "
        "libtbb-dev libeigen3-dev "
        "iverilog verilator yosys z3 boolector nextpnr-ice40 fpga-icestorm "
        "openjdk-11-jre-headless capnproto libcapnp-dev tcl graphviz sqlite3 "
        "nodejs npm procps less"
    )


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1 \\
            PYTHONPATH={WORKDIR}/utils \\
            LANG=C.UTF-8 \\
            LC_ALL=C.UTF-8
        """
    ).strip()


def _yosys_install() -> str:
    return dedent(
        f"""
        RUN git init /opt/yosys-src && \\
            git -C /opt/yosys-src remote add origin https://github.com/YosysHQ/yosys.git && \\
            git -C /opt/yosys-src fetch --depth 1 origin {YOSYS_COMMIT} && \\
            git -C /opt/yosys-src checkout --detach FETCH_HEAD && \\
            git -C /opt/yosys-src submodule update --init --recursive --depth 1 && \\
            make -C /opt/yosys-src config-gcc && \\
            make -C /opt/yosys-src -j8 && \\
            make -C /opt/yosys-src install && \\
            rm -rf /opt/yosys-src
        """
    ).strip()


def _yosys_vpr_install() -> str:
    return dedent(
        f"""
        RUN git init /opt/yosys-vpr-src && \
            git -C /opt/yosys-vpr-src remote add origin https://github.com/YosysHQ/yosys.git && \
            git -C /opt/yosys-vpr-src fetch --depth 1 origin {YOSYS_VPR_COMMIT} && \
            git -C /opt/yosys-vpr-src checkout --detach FETCH_HEAD && \
            git -C /opt/yosys-vpr-src submodule update --init --recursive --depth 1 && \
            make -C /opt/yosys-vpr-src config-gcc && \
            printf 'CXXFLAGS += -include limits\\n' >> /opt/yosys-vpr-src/Makefile.conf && \
            make -C /opt/yosys-vpr-src -j8 PREFIX=/opt/yosys-vpr && \
            make -C /opt/yosys-vpr-src install PREFIX=/opt/yosys-vpr && \
            rm -rf /opt/yosys-vpr-src
        """
    ).strip()


def _vpr_install() -> str:
    return dedent(
        f"""
        RUN git init /opt/vtr-src && \\
            git -C /opt/vtr-src remote add origin https://github.com/verilog-to-routing/vtr-verilog-to-routing.git && \\
            git -C /opt/vtr-src fetch --depth 1 origin {VTR_COMMIT} && \\
            git -C /opt/vtr-src checkout --detach FETCH_HEAD && \\
            git -C /opt/vtr-src submodule update --init --recursive --depth 1 && \\
            cmake -S /opt/vtr-src -B /opt/vtr-src/build -G Ninja \\
              -DVTR_IPO_BUILD=off -DVPR_USE_EZGL=off \\
              -DCMAKE_DISABLE_FIND_PACKAGE_TBB=TRUE \\
              -DVPR_EXECUTION_ENGINE=serial -DTATUM_EXECUTION_ENGINE=serial \\
              -DWITH_ABC=off -DWITH_YOSYS=off -DWITH_ODIN=off && \\
            cmake --build /opt/vtr-src/build --target vpr -- -j8 && \\
            install -m 0755 /opt/vtr-src/build/vpr/vpr /usr/local/bin/vpr && \\
            rm -rf /opt/vtr-src
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            make --version && \\
            cmake --version && \\
            ninja --version && \\
            gcc --version && \\
            g++ --version && \\
            python3 --version && \\
            python3 -c 'import git, intervaltree, lxml, numpy, ply, pytest, scipy, yaml' && \\
            xmllint --version && \\
            iverilog -V && \\
            vvp -V && \\
            verilator --version && \\
            yosys -V && \\
            /usr/bin/yosys -V && \\
            /opt/yosys-vpr/bin/yosys -V && \\
            /opt/yosys-vpr/bin/yosys -p 'help synth_xilinx' | grep -q -- '-vpr' && \\
            /opt/yosys-vpr/bin/yosys -p 'help synth_xilinx' | grep -q -- '-abc9' && \\
            /opt/yosys-vpr/bin/yosys -qp 'synth_xilinx -vpr -abc9 -iopad -run begin:begin' && \\
            vpr --version && \\
            z3 --version && \\
            nextpnr-ice40 --version && \\
            command -v icepack && \\
            capnp --version && \\
            java -version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[f4pga-arch-defs] preparing portable baseline {base_commit}"
        test -f Makefile
        test -f requirements.txt
        test -f utils/lib/rr_graph/graph.py

        # This import and behavioral assertion exercise the rr_graph library
        # that is present across the selected 2018-2023 candidate history.
        PYTHONPATH="$PWD/utils" python3 - <<'PY'
        from lib.rr_graph.graph import parse_net
        assert parse_net("tile.pin[3]") == ("tile", "pin", [3])
        PY

        # CMake-era trees have a tiny portable Verilog entry point.  Keep the
        # Make-only 2018 bases usable through the Python probe above.
        if [[ -f tests/0-const/const.v ]]; then
          iverilog -g2012 -s top -o /tmp/f4pga-const.vvp tests/0-const/const.v
          vvp /tmp/f4pga-const.vvp
          yosys -qp 'read_verilog tests/0-const/const.v; hierarchy -top top; proc; check'
          rm -f /tmp/f4pga-const.vvp
        fi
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
        # Case preparation may initialize only the submodules it needs.  Fold
        # any such worktrees into the case-owned baseline before removing the
        # upstream Git metadata.
        find . -mindepth 2 -name .git -exec rm -rf {{}} +
        rm -rf .git
        git init -q
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -q -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class F4pgaArchDefsImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                dedent(
                    f"""
                    RUN apt-get -o Acquire::Check-Date=false update && \\
                        apt-get install -y --no-install-recommends {_base_os_packages()} && \\
                        rm -rf /var/lib/apt/lists/*
                    """
                ).strip(),
                _yosys_install(),
                _yosys_vpr_install(),
                _vpr_install(),
                _toolchain_probe(),
                dedent(
                    f"""
                    RUN mkdir -p /workspace /opt/repoenv && \\
                        git clone --no-checkout https://github.com/{REPO}.git {self.workdir} && \\
                        git -C {self.workdir} fetch origin \\
                          refs/heads/{HISTORICAL_BRANCH}:refs/remotes/origin/{HISTORICAL_BRANCH} && \\
                        git -C {self.workdir} cat-file -e {HISTORICAL_BASE_COMMIT}^{{commit}} && \\
                        printf '%s\\n' {self.profile.name} > /opt/repoenv/repo_profile
                    """
                ).strip(),
                f"ENV PYTHONPATH={self.workdir}:{self.workdir}/utils",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class F4pgaArchDefsImageDefault(ImageDefault):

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


class F4pgaArchDefsTemplate(RepoTemplate):
    repo = REPO
    language = "jupyter_notebook"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return F4pgaArchDefsImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return F4pgaArchDefsImageDefault(self.get_profile(profile_name), task)


template = F4pgaArchDefsTemplate()
