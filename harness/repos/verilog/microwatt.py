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


REPO = "antonblanchard/microwatt"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ghdl/vunit:llvm"
PROFILES = {
    "ghdl5-vunit-powerpc64": Profile(
        name="ghdl5-vunit-powerpc64",
        image_name="hwe-microwatt-ghdl5-vunit-powerpc64:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc g++ gawk bc perl pkg-config "
        "python3 python3-venv python3-pip "
        "iverilog verilator yosys "
        "gcc-powerpc64le-linux-gnu binutils-powerpc64le-linux-gnu "
        "gcc-powerpc64-linux-gnu binutils-powerpc64-linux-gnu "
        "procps less time"
    )


def _runtime_env() -> str:
    return dedent(
        r"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LANG=C.UTF-8 \
            LC_ALL=C.UTF-8 \
            CROSS_COMPILE=powerpc64le-linux-gnu- \
            PATH=/opt/microwatt-venv/bin:$PATH \
            MAKEFLAGS=-j8
        """
    ).strip()


def _python_environment() -> str:
    return dedent(
        r"""
        RUN python3 -m venv /opt/microwatt-venv && \
            python -m pip install --no-cache-dir --upgrade \
              pip==25.2 setuptools==69.5.1 wheel==0.45.1 && \
            python -m pip install --no-cache-dir \
              setuptools_scm==6.4.2 && \
            python -m pip install --no-cache-dir --no-build-isolation \
              vunit_hdl==4.7.1 && \
            python -m pip install --no-cache-dir fusesoc==2.4.6 && \
            printf '%s\n' '#!/bin/sh' \
              'exec /opt/microwatt-venv/bin/python "$@"' \
              > /usr/local/bin/microwatt-python && \
            chmod 0755 /usr/local/bin/microwatt-python && \
            ln -sf /usr/local/bin/microwatt-python /usr/local/bin/python && \
            ln -sf /usr/local/bin/microwatt-python /usr/local/bin/python3 && \
            ln -sf /opt/microwatt-venv/bin/pip /usr/local/bin/pip && \
            ln -sf /opt/microwatt-venv/bin/fusesoc /usr/local/bin/fusesoc
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        r"""
        RUN git --version && \
            make --version && \
            gcc --version && \
            g++ --version && \
            python --version && \
            ghdl --version && \
            powerpc64le-linux-gnu-gcc --version && \
            powerpc64-linux-gnu-gcc --version && \
            iverilog -V && \
            verilator --version && \
            yosys -V && \
            fusesoc --version && \
            python -c "import vunit; print(vunit.__file__)"
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[microwatt] prepare {base_commit}"
        test -f Makefile
        test -f core_tb.vhdl

        # core_tb is the stable GHDL/VHPI entry point across the selected
        # 2019-2026 history.  Case-owned preparation may instead build only
        # the focused unit or software-driven target needed by its PR.
        make core_tb
        test -x core_tb
        """
    ).strip()


class MicrowattImageBase(ImageBase):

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
                _python_environment(),
                _toolchain_probe(),
                dedent(
                    f"""
                    RUN mkdir -p /workspace && \\
                        git clone https://github.com/{REPO}.git {self.workdir} && \\
                        git -C {self.workdir} fetch --force --tags origin
                    """
                ).strip(),
                # Early Makefiles issue concurrent `ghdl -a` commands against
                # one work library.  Clear the build-time default so those
                # revisions remain race-free; cases can parallelize safe
                # software or modern monolithic targets explicitly.
                'ENV MAKEFLAGS=""',
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class MicrowattImageDefault(ImageDefault):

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


class MicrowattTemplate(RepoTemplate):
    repo = REPO
    language = "verilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return MicrowattImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return MicrowattImageDefault(self.get_profile(profile_name), task)


template = MicrowattTemplate()
