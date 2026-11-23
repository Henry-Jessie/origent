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


REPO = "bespoke-silicon-group/basejump_stl"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
PROFILES = {
    "oss-sim": Profile(
        name="oss-sim",
        image_name="hwe-basejump-stl-oss-sim:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils file findutils "
        "coreutils sed grep gawk bc time make build-essential gcc g++ "
        "cmake ninja-build pkg-config bison flex perl tcl "
        "python3 python-is-python3 python3-dev python3-venv python3-pip "
        "iverilog verilator yosys z3 procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            LANG=C.UTF-8 \\
            LC_ALL=C.UTF-8
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            make --version && \\
            gcc --version && \\
            g++ --version && \\
            cmake --version && \\
            ninja --version && \\
            python3 --version && \\
            iverilog -V && \\
            verilator --version && \\
            yosys -V && \\
            z3 --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        if [[ ! -d bsg_misc || ! -d testing ]]; then
          echo "[basejump_stl] expected repository layout at {base_commit}" >&2
          exit 20
        fi

        if [[ -f bsg_misc/bsg_defines.sv ]]; then
          test -f bsg_misc/bsg_dff.sv
        elif [[ -f bsg_misc/bsg_defines.v ]]; then
          test -f bsg_misc/bsg_dff.v
        else
          echo "[basejump_stl] no bsg_defines source at {base_commit}" >&2
          exit 21
        fi

        probe_dir=$(mktemp -d)
        trap 'rm -rf "$probe_dir"' EXIT
        cat > "$probe_dir/tool_probe.sv" <<'EOF'
        module tool_probe;
          logic [3:0] value;
          initial begin
            value = 4'h5;
            if (value !== 4'h5) $fatal(1, "tool probe failed");
            $display("BASEJUMP_STL_OSS_SIM_READY");
          end
        endmodule
        EOF
        iverilog -g2012 -s tool_probe -o "$probe_dir/tool_probe" "$probe_dir/tool_probe.sv"
        vvp "$probe_dir/tool_probe"
        verilator --lint-only --timing -Wno-fatal "$probe_dir/tool_probe.sv"
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        git clean -ffd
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
        """
    ).strip()


class BasejumpStlImageBase(ImageBase):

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
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} fetch --no-tags origin \\\n"
                    "      refs/pull/9/head:refs/remotes/origin/hwe/pr9 \\\n"
                    "      refs/pull/15/head:refs/remotes/origin/hwe/pr15 \\\n"
                    "      refs/pull/358/head:refs/remotes/origin/hwe/pr358 && \\\n"
                    f"    git -C {self.workdir} cat-file -e 246725a41f000eee77e7c741bf9df10a3d65d7ce^{{commit}} && \\\n"
                    f"    git -C {self.workdir} cat-file -e f38b84c85e8f87fdc6b7805ffd2e826d4f61459d^{{commit}} && \\\n"
                    f"    git -C {self.workdir} cat-file -e 19352b5df604e9e89df6646691afc8aff5eec696^{{commit}}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class BasejumpStlImageDefault(ImageDefault):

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


class BasejumpStlTemplate(RepoTemplate):
    repo = REPO
    language = "systemverilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return BasejumpStlImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return BasejumpStlImageDefault(self.get_profile(profile_name), task)


template = BasejumpStlTemplate()
