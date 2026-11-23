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


REPO = "openhwgroup/core-v-verif"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"

# These two cv32e20/dev bases are valid candidate commits but are not reachable
# from the repository's currently advertised branch tips.  Fetch them explicitly
# so the repository image covers every selected HWE base commit.
DETACHED_BASE_COMMITS = (
    "33493feaa3dd96de0ffd30da59cda2cc953ea30e",
    "2f551d3a00d3d57d60e71bcb6de8171a5a775c6a",
)

PROFILES = {
    "sv-oss-riscv": Profile(
        name="sv-oss-riscv",
        image_name="hwe-core-v-verif-sv-oss-riscv:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc g++ clang cmake ninja-build pkg-config ccache "
        "autoconf automake autotools-dev libtool flex bison gawk texinfo gperf "
        "libgmp-dev libmpfr-dev libmpc-dev libboost-regex-dev "
        "libboost-system-dev libyaml-cpp-dev device-tree-compiler "
        "python3 python3-dev python3-venv python3-pip python3-yaml "
        "python3-jinja2 python3-ruamel.yaml python3-pexpect python3-pandas "
        "python3-bitstring python3-tabulate perl "
        "verilator iverilog yosys z3 boolector "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf "
        "procps less time"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            LC_ALL=C.UTF-8 \\
            LANG=C.UTF-8 \\
            CORE_V_VERIF=/workspace/core-v-verif \\
            CV_SW_TOOLCHAIN=/usr \\
            CV_SW_PREFIX=riscv64-unknown-elf- \\
            RISCV=/usr \\
            RISCV_PREFIX=riscv64-unknown-elf-
        """
    ).strip()


def _toolchain_aliases() -> str:
    return dedent(
        """
        RUN for tool in /usr/bin/riscv64-unknown-elf-*; do \\
              suffix="${tool##*riscv64-unknown-elf-}"; \\
              ln -sf "$tool" "/usr/local/bin/riscv32-unknown-elf-$suffix"; \\
            done
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            make --version && \\
            gcc --version && \\
            g++ --version && \\
            python3 --version && \\
            verilator --version && \\
            iverilog -V && \\
            yosys -V && \\
            z3 --version && \\
            boolector --version && \\
            riscv64-unknown-elf-gcc --version && \\
            riscv32-unknown-elf-gcc --version
        """
    ).strip()


def _clone_stage(workdir: str) -> str:
    detached = " ".join(DETACHED_BASE_COMMITS)
    checks = " && \\\n            ".join(
        f"git cat-file -e {commit}^{{commit}}" for commit in DETACHED_BASE_COMMITS
    )
    return dedent(
        f"""
        RUN mkdir -p /workspace && \\
            git clone https://github.com/{REPO}.git {workdir} && \\
            cd {workdir} && \\
            git fetch --no-tags origin {detached} && \\
            {checks}
        """
    ).strip()


def _checkout_before_prepare(base_commit: str) -> str:
    # Keep the source clone's Git metadata until the case-owned preparation has
    # run.  Recent Spike cases can therefore initialize the yaml-cpp submodule
    # only when their selected commit and focused build actually require it.
    return dedent(
        f"""
        cd {WORKDIR}
        git checkout --force {base_commit}
        git clean -ffdx
        """
    ).strip()


def _snapshot_after_prepare() -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        find . -mindepth 2 -name .git -type f -delete
        find . -mindepth 2 -name .git -type d -prune -exec rm -rf {{}} +
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -m "source and prepared baseline snapshot"

        {prepared_snapshot_stage(workdir=WORKDIR, base_commit_path=BASE_COMMIT_PATH)}
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[core-v-verif] prepare {base_commit}"
        test -s lib/sim_libs/cluster_clock_gating.sv

        smoke_dir="$(mktemp -d)"
        trap 'rm -rf "$smoke_dir"' EXIT
        cat > "$smoke_dir/tb.sv" <<'SV'
        module tb;
          logic clk_i = 0;
          logic en_i = 0;
          logic test_en_i = 0;
          logic clk_o;
          cluster_clock_gating dut (.*);
          initial begin
            #1 en_i = 1;
            #1 clk_i = 1;
            #1;
            if (clk_o !== 1'b1) $fatal(1, "clock gate did not open");
            clk_i = 0;
            #1 en_i = 0;
            #1 clk_i = 1;
            #1;
            if (clk_o !== 1'b0) $fatal(1, "clock gate did not close");
            $display("CORE_V_VERIF_PROFILE_SMOKE_PASS");
            $finish;
          end
        endmodule
        SV
        iverilog -g2012 -DVERILATOR -D__USE_COREV_SIMULATION_MODELS__ \\
          -s tb -o "$smoke_dir/smoke.vvp" \\
          lib/sim_libs/cluster_clock_gating.sv "$smoke_dir/tb.sv"
        vvp "$smoke_dir/smoke.vvp"
        verilator --lint-only -Wno-fatal -DVERILATOR \\
          -D__USE_COREV_SIMULATION_MODELS__ \\
          lib/sim_libs/cluster_clock_gating.sv
        riscv64-unknown-elf-gcc -march=rv32imc -mabi=ilp32 \\
          -x assembler-with-cpp -c /dev/null -o "$smoke_dir/empty.o"
        """
    ).strip()


class CoreVVerifImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                'LABEL org.opencontainers.image.source="https://github.com/openhwgroup/core-v-verif"',
                'LABEL hwe.repo="openhwgroup/core-v-verif" hwe.profile="sv-oss-riscv"',
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                _toolchain_aliases(),
                _toolchain_probe(),
                _clone_stage(self.workdir),
                # Several pinned pre-2023 Spike/FESVR revisions use uint8_t and
                # uint64_t through transitive includes.  Expose an opt-in flag
                # for those case-owned vendor builds; do not set CXXFLAGS
                # globally because it interferes with Verilator-generated PCH.
                (
                    'ENV HWE_HISTORICAL_SPIKE_CXXFLAGS="-include cstdint" \\\n'
                    '    VERILATOR_INSTALL_DIR=/usr'
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class CoreVVerifImageDefault(ImageDefault):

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
                + _checkout_before_prepare(self.task.base_commit),
                setup_script.rstrip(),
                _snapshot_after_prepare(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class CoreVVerifTemplate(RepoTemplate):
    repo = REPO
    language = "assembly"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return CoreVVerifImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return CoreVVerifImageDefault(self.get_profile(profile_name), task)


template = CoreVVerifTemplate()
