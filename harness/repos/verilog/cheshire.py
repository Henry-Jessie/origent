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


REPO = "pulp-platform/cheshire"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
BENDER_VERSION = "0.27.1"
BENDER_ARCHIVE = f"bender-{BENDER_VERSION}-x86_64-linux-gnu.tar.gz"
BENDER_SHA256 = "52fdb2e9f13bfa5a42c21d08ce113db6f231524640350041d274ca62b3b1151e"
PROFILES = {
    "bender027-rv64gcc13-vlt5": Profile(
        name="bender027-rv64gcc13-vlt5",
        image_name="hwe-cheshire-bender027-rv64gcc13-vlt5:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils procps less "
        "make gcc g++ cmake ninja-build pkg-config autoconf automake "
        "bison flex gawk perl help2man util-linux "
        "python3 python3-dev python3-venv python3-pip python-is-python3 "
        "iverilog verilator gtkwave "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf "
        "device-tree-compiler gdisk dosfstools "
        "libelf-dev libfl-dev zlib1g-dev tcl-dev"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            PATH=/opt/cheshire-venv/bin:/opt/bender:$PATH
        """
    ).strip()


def _python_environment() -> str:
    return dedent(
        """
        RUN python3 -m venv /opt/cheshire-venv && \
            python -m pip install --no-cache-dir --upgrade \
              pip==25.1.1 setuptools==75.8.0 wheel==0.45.1 && \
            python -m pip install --no-cache-dir \
              requests==2.32.3 hjson==3.1.0 Mako==1.3.5 PyYAML==6.0.2 \
              tabulate==0.9.0 yapf==0.40.2 mkdocs==1.6.0 \
              mkdocs-material==9.5.31 markdown-grid-tables==0.3.1 \
              tclint==0.4.2 && \
            python -m pip install --no-cache-dir --no-build-isolation flatdict==4.0.1
        """
    ).strip()


def _riscv_lto_layout_compat() -> str:
    return dedent(
        """
        RUN riscv_lto_path="$(riscv64-unknown-elf-gcc -print-file-name=liblto_plugin.so)" && \
            riscv_lto_dir="$(dirname "$riscv_lto_path")" && \
            riscv_lto_version="$(basename "$riscv_lto_dir")" && \
            mkdir -p /usr/libexec/gcc/riscv64-unknown-elf && \
            ln -s "$riscv_lto_dir" \
              "/usr/libexec/gcc/riscv64-unknown-elf/$riscv_lto_version" && \
            test -f "/usr/libexec/gcc/riscv64-unknown-elf/$riscv_lto_version/liblto_plugin.so"
        """
    ).strip()


def _bender_install() -> str:
    return dedent(
        f"""
        RUN mkdir -p /opt/bender && \
            curl --proto '=https' --tlsv1.2 -LsSf \
              https://github.com/pulp-platform/bender/releases/download/v{BENDER_VERSION}/{BENDER_ARCHIVE} \
              -o /tmp/{BENDER_ARCHIVE} && \
            echo "{BENDER_SHA256}  /tmp/{BENDER_ARCHIVE}" | sha256sum -c - && \
            tar -xzf /tmp/{BENDER_ARCHIVE} -C /opt/bender && \
            rm -f /tmp/{BENDER_ARCHIVE}
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            bender --version && \
            python --version && \
            gcc --version && \
            g++ --version && \
            riscv64-unknown-elf-gcc --version && \
            riscv64-unknown-elf-objdump --version && \
            dtc --version && \
            iverilog -V && \
            verilator --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[Cheshire] prepare {base_commit}"
        test -f Bender.yml
        test -f cheshire.mk

        if [[ -f .gitmodules ]] && git ls-files --error-unmatch sw/deps/printf >/dev/null 2>&1; then
          git submodule sync -- sw/deps/printf
          git submodule update --init --recursive sw/deps/printf
        fi

        bender checkout
        # Old Make graphs can invoke the same OpenTitan generator twice in
        # parallel and race on its staging directory.  Keep generation serial.
        make -j1 hw-all
        make -j1 sim-all
        test -s target/sim/vsim/compile.cheshire_soc.tcl

        python - <<'PY'
        import hjson
        import mako
        import yaml
        print("[Cheshire] Python build dependencies import successfully")
        PY
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        """
    ).strip()


def _prepared_snapshot_script() -> str:
    return dedent(
        f"""
        find . -mindepth 2 -name .git -exec rm -rf {{}} +
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class CheshireImageBase(ImageBase):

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
                _python_environment(),
                _riscv_lto_layout_compat(),
                _bender_install(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                'LABEL org.hwe-bench.repo="pulp-platform/cheshire"',
                'LABEL org.hwe-bench.profile="bender027-rv64gcc13-vlt5"',
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class CheshireImageDefault(ImageDefault):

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


class CheshireTemplate(RepoTemplate):
    repo = REPO
    language = "verilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return CheshireImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return CheshireImageDefault(self.get_profile(profile_name), task)


template = CheshireTemplate()
