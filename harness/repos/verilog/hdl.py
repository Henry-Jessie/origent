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


REPO = "analogdevicesinc/hdl"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"

# These historical PR bases are valid candidate commits but are not reachable
# from the repository's currently advertised branches. GitHub still serves the
# objects by exact SHA, so retain explicit refs in the profile clone.
HISTORICAL_BASE_COMMITS = (
    "c97b242da105e98795b0f06c17985b646f2c4fb6",
    "b75962e368141705ece0c9a13d72aba739562f8a",
    "22a974eddab7e311ab55efc8e72292f8aa6b0e7b",
)

PROFILES = {
    "iverilog11-make": Profile(
        name="iverilog11-make",
        image_name="hwe-hdl-iverilog11:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc g++ gawk bc perl python3 python3-venv python3-pip tcl "
        "iverilog verilator yosys procps less time"
    )


def _runtime_env() -> str:
    return dedent(
        r"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LANG=C.UTF-8 \
            LC_ALL=C.UTF-8 \
            SIMULATOR=iverilog
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        r"""
        RUN git --version && \
            make --version && \
            gcc --version && \
            g++ --version && \
            python3 --version && \
            printf 'puts [info patchlevel]\n' | tclsh && \
            iverilog -V && \
            vvp -V && \
            verilator --version && \
            yosys -V
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        if [[ ! -f Makefile || ! -d library ]]; then
          echo "[hdl] expected Makefile and library/ at {base_commit}" >&2
          exit 20
        fi

        # This repository's portable regression entry point has remained
        # available across the selected 2018-2026 history. It checks that the
        # checked-out tree and Icarus flow are usable without vendor tools.
        SIMULATOR=iverilog bash library/jesd204/tb/scrambler_tb
        rm -rf library/jesd204/tb/run library/jesd204/tb/vcd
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


def _source_snapshot_script() -> str:
    return dedent(
        """
        rm -rf .git
        git init -q
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -q -m "source baseline snapshot"
        """
    ).strip()


def _historical_fetch_stages() -> str:
    return "\n\n".join(
        f"RUN git -C {WORKDIR} fetch origin "
        f"{commit}:refs/hwe/base/{commit}"
        for commit in HISTORICAL_BASE_COMMITS
    )


class HdlImageBase(ImageBase):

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
                _toolchain_probe(),
                dedent(
                    rf"""
                    RUN mkdir -p /workspace && \
                        git clone https://github.com/{REPO}.git {self.workdir}
                    """
                ).strip(),
                _historical_fetch_stages(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class HdlImageDefault(ImageDefault):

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
                _source_snapshot_script(),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class HdlTemplate(RepoTemplate):
    repo = REPO
    language = "verilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return HdlImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return HdlImageDefault(self.get_profile(profile_name), task)


template = HdlTemplate()
