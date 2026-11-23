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


REPO = "openhwgroup/cv32e40s"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
PROFILES = {
    "sv-oss": Profile(
        name="sv-oss",
        image_name="hwe-cv32e40s-sv-oss:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip "
        "zip tar gzip bzip2 file findutils coreutils make gcc g++ pkg-config "
        "python3 python3-venv python3-pip perl procps less time "
        "verilator iverilog yosys z3 boolector "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf"
    )


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            DESIGN_RTL_DIR={WORKDIR}/rtl \\
            RISCV_PREFIX=riscv64-unknown-elf-
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            verilator --version && \\
            iverilog -V && \\
            yosys -V && \\
            z3 --version && \\
            boolector --version && \\
            riscv64-unknown-elf-gcc --version && \\
            python3 --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[CV32E40S] prepare {base_commit}"
        test -s cv32e40s_manifest.flist
        test -f rtl/cv32e40s_ff_one.sv
        test -f rtl/cv32e40s_popcnt.sv

        smoke_dir="$(mktemp -d)"
        trap 'rm -rf "$smoke_dir"' EXIT
        cat > "$smoke_dir/tb.sv" <<'SV'
        module tb;
          logic [31:0] in_i;
          logic [5:0] result_o;
          cv32e40s_popcnt dut (.*);
          initial begin
            in_i = 32'hf0f0_0101;
            #1;
            if (result_o !== 6'd10) $fatal(1, "popcount smoke failed: %0d", result_o);
            $display("CV32E40S_PROFILE_SMOKE_PASS");
            $finish;
          end
        endmodule
        SV
        iverilog -g2012 -s tb -o "$smoke_dir/smoke.vvp" \\
          rtl/cv32e40s_popcnt.sv "$smoke_dir/tb.sv"
        vvp "$smoke_dir/smoke.vvp"
        verilator --lint-only -Wall -Wno-fatal rtl/cv32e40s_ff_one.sv
        riscv64-unknown-elf-gcc -march=rv32imc -mabi=ilp32 \\
          -x c -c /dev/null -o "$smoke_dir/empty.o"
        """
    ).strip()


class Cv32e40sImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                'LABEL org.opencontainers.image.source="https://github.com/openhwgroup/cv32e40s"',
                'LABEL hwe.repo="openhwgroup/cv32e40s" hwe.profile="sv-oss"',
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    test -d {self.workdir}/.git"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class Cv32e40sImageDefault(ImageDefault):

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


class Cv32e40sTemplate(RepoTemplate):
    repo = REPO
    language = "systemverilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return Cv32e40sImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return Cv32e40sImageDefault(self.get_profile(profile_name), task)


template = Cv32e40sTemplate()
