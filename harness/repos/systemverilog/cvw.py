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


REPO = "openhwgroup/cvw"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
VERILATOR_VERSION = "5.036"
VERILATOR_ARCHIVE = f"verilator-{VERILATOR_VERSION}.tar.gz"
VERILATOR_SHA256 = (
    "4199964882d56cf6a19ce80c6a297ebe3b0c35ea81106cd4f722342594337c47"
)
UV_VERSION = "0.8.13"
PROFILES = {
    "verilator5-riscv-gcc13": Profile(
        name="verilator5-riscv-gcc13",
        image_name="hwe-cvw-verilator5-riscv-gcc13:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils procps less "
        "make gawk bc build-essential gcc g++ autoconf automake libtool flex "
        "bison help2man perl ccache pkg-config cmake ninja-build numactl "
        "device-tree-compiler z3 libfl2 libfl-dev zlib1g-dev libgoogle-perftools-dev "
        "libglib2.0-dev libpixman-1-dev libgmp-dev libmpfr-dev libmpc-dev "
        "python3 python3-dev python3-venv python3-pip python-is-python3 "
        "iverilog gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf"
    )


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            RISCV=/opt/riscv \\
            WALLY={WORKDIR} \\
            LD_LIBRARY_PATH=/opt/riscv/lib \\
            PATH=/opt/cvw-python/bin:/opt/verilator/bin:/opt/riscv/bin:$PATH
        """
    ).strip()


def _verilator_install() -> str:
    url = (
        "https://github.com/verilator/verilator/archive/refs/tags/"
        f"v{VERILATOR_VERSION}.tar.gz"
    )
    return dedent(
        f"""
        RUN curl -L --fail --retry 4 --retry-all-errors {url} \\
              -o /tmp/{VERILATOR_ARCHIVE} && \\
            echo "{VERILATOR_SHA256}  /tmp/{VERILATOR_ARCHIVE}" | sha256sum -c - && \\
            tar -xzf /tmp/{VERILATOR_ARCHIVE} -C /tmp && \\
            cd /tmp/verilator-{VERILATOR_VERSION} && \\
            autoconf && \\
            ./configure --prefix=/opt/verilator && \\
            make -j8 && \\
            make install && \\
            rm -rf /tmp/{VERILATOR_ARCHIVE} /tmp/verilator-{VERILATOR_VERSION}
        """
    ).strip()


def _riscv_layout() -> str:
    return dedent(
        r"""
        RUN mkdir -p /opt/riscv/bin /opt/riscv/lib \
              /opt/riscv/riscv-gnu-toolchain/bin && \
            for tool in /usr/bin/riscv64-unknown-elf-*; do \
              name="${tool##*/}"; \
              suffix="${name#riscv64-unknown-elf-}"; \
              ln -sf "$tool" "/opt/riscv/bin/$name"; \
              ln -sf "$tool" "/opt/riscv/bin/riscv32-unknown-elf-$suffix"; \
              ln -sf "$tool" "/opt/riscv/riscv-gnu-toolchain/bin/$name"; \
              ln -sf "$tool" "/opt/riscv/riscv-gnu-toolchain/bin/riscv32-unknown-elf-$suffix"; \
            done && \
            printf '%s\n' \
              'export RISCV=/opt/riscv' \
              'export PATH=/opt/cvw-python/bin:/opt/verilator/bin:/opt/riscv/bin:$PATH' \
              'export LD_LIBRARY_PATH=/opt/riscv/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}' \
              > /opt/riscv/site-setup.sh
        """
    ).strip()


def _python_tools() -> str:
    return dedent(
        f"""
        RUN python3 -m venv /opt/cvw-python && \\
            /opt/cvw-python/bin/pip install --no-cache-dir \\
              pip setuptools wheel uv=={UV_VERSION}
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        r"""
        RUN git --version && \
            make --version && \
            gcc --version && \
            g++ --version && \
            verilator --version && \
            iverilog -V && \
            riscv64-unknown-elf-gcc --version && \
            riscv32-unknown-elf-gcc --version && \
            python3 --version && \
            uv --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[CVW] default preparation for {base_commit}"
        export WALLY={WORKDIR}
        export RISCV=/opt/riscv

        verilator --version
        iverilog -V
        riscv64-unknown-elf-gcc --version
        uv --version

        if [[ -x pipelined/regression/regression-wally ]]; then
          regression_entry=pipelined/regression/regression-wally
        elif [[ -x sim/regression-wally ]]; then
          regression_entry=sim/regression-wally
        elif [[ -x bin/regression-wally ]]; then
          regression_entry=bin/regression-wally
        else
          echo "[CVW] no recognized regression entry point at {base_commit}" >&2
          exit 20
        fi
        echo "[CVW] regression entry: $regression_entry"

        smoke_dir=$(mktemp -d)
        trap 'rm -rf "$smoke_dir"' EXIT
        cat > "$smoke_dir/tool_smoke.sv" <<'SV'
        module tool_smoke;
          initial begin
            $display("CVW_VERILATOR_SMOKE_PASS");
            $finish;
          end
        endmodule
        SV
        verilator --binary --timing -Wno-fatal \
          --Mdir "$smoke_dir/obj_dir" "$smoke_dir/tool_smoke.sv" \
          -o cvw_tool_smoke
        "$smoke_dir/obj_dir/cvw_tool_smoke" | grep -F CVW_VERILATOR_SMOKE_PASS

        cat > "$smoke_dir/riscv_smoke.S" <<'ASM'
        .section .text
        .globl _start
        _start:
          addi x1, x0, 1
        ASM
        riscv64-unknown-elf-gcc -march=rv32i -mabi=ilp32 -c \
          "$smoke_dir/riscv_smoke.S" -o "$smoke_dir/riscv_smoke.o"
        test -s "$smoke_dir/riscv_smoke.o"
        """
    ).strip()


def _checkout_stage(base_commit: str) -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        if ! git cat-file -e '{base_commit}^{{commit}}' 2>/dev/null; then
          echo "[CVW] fetching unreachable historical base {base_commit}"
          git fetch --no-tags origin {base_commit}
        fi
        git checkout --force {base_commit}
        git clean -ffd
        """
    ).strip()


def _snapshot_setup() -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        find . -mindepth 2 -name .git -prune -exec rm -rf {{}} +
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -m "source and dependency baseline snapshot"
        """
    ).strip()


class CvwImageBase(ImageBase):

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
                _riscv_layout(),
                _python_tools(),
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


class CvwImageDefault(ImageDefault):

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
                _checkout_stage(self.task.base_commit),
                setup_script.rstrip(),
                _snapshot_setup(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class CvwTemplate(RepoTemplate):
    repo = REPO
    language = "systemverilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return CvwImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return CvwImageDefault(self.get_profile(profile_name), task)


template = CvwTemplate()
