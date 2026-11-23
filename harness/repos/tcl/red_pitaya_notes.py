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


REPO = "pavel-demin/red-pitaya-notes"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
PROFILES = {
    "oss-c-tcl-rtl": Profile(
        name="oss-c-tcl-rtl",
        image_name="hwe-red-pitaya-notes-oss:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip zip "
        "tar gzip bzip2 file findutils coreutils procps less make gawk bc pkg-config "
        "gcc g++ gcc-arm-linux-gnueabihf binutils-arm-linux-gnueabihf "
        "tcl tk tcllib iverilog verilator yosys device-tree-compiler "
        "python3 python3-dev python3-venv python3-pip python3-numpy python3-scipy "
        "libfftw3-dev libi2c-dev libusb-1.0-0-dev"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            LC_ALL=C.UTF-8 \\
            LANG=C.UTF-8 \\
            PYTHONDONTWRITEBYTECODE=1
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            make --version && \\
            gcc --version && \\
            arm-linux-gnueabihf-gcc --version && \\
            echo 'puts [info patchlevel]' | tclsh && \\
            python3 --version && \\
            iverilog -V && \\
            verilator --version && \\
            yosys -V && \\
            dtc --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[red-pitaya-notes] prepare {base_commit}"
        test -f Makefile
        test -d cores
        test -d projects
        test -f cfg/ports.tcl
        git ls-files '*.tcl' '*.v' '*.c' '*.py' >/tmp/red-pitaya-source-list.txt
        test -s /tmp/red-pitaya-source-list.txt
        echo 'puts [info patchlevel]' | tclsh
        iverilog -V >/dev/null
        verilator --version
        yosys -V
        """
    ).strip()


class RedPitayaNotesImageBase(ImageBase):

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
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class RedPitayaNotesImageDefault(ImageDefault):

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


class RedPitayaNotesTemplate(RepoTemplate):
    repo = REPO
    language = "tcl"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return RedPitayaNotesImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return RedPitayaNotesImageDefault(self.get_profile(profile_name), task)


template = RedPitayaNotesTemplate()
