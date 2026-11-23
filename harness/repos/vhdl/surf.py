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


REPO = "slaclab/surf"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
GHDL_VERSION = "6.0.0"
GHDL_ARCHIVE = f"ghdl-mcode-{GHDL_VERSION}-ubuntu24.04-x86_64.tar.gz"
GHDL_SHA256 = "30d6a977b8456d140bbafecbbe64b1947a3d92eeae8f5e6d9f528a174f9566e7"
RUCKUS_COMMIT = "d9b775a8f0538fedb8134e809a976e5287c2cbb7"
PROFILES = {
    "ghdl6-cocotb2": Profile(
        name="ghdl6-cocotb2",
        image_name="hwe-surf-ghdl6-cocotb2:v2",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils make gcc g++ "
        "pkg-config tcl python3 python3-dev python3-pip python3-venv "
        "python-is-python3 libffi-dev libzmq3-dev procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1 \\
            PATH=/opt/venv/bin:/opt/ghdl/bin:$PATH \\
            MODULES=/workspace \\
            RUCKUS_DIR=/workspace/ruckus
        """
    ).strip()


def _toolchain_install() -> str:
    ghdl_url = (
        "https://github.com/ghdl/ghdl/releases/download/"
        f"v{GHDL_VERSION}/{GHDL_ARCHIVE}"
    )
    return dedent(
        f"""
        RUN wget -q {ghdl_url} -O /tmp/{GHDL_ARCHIVE} && \\
            echo "{GHDL_SHA256}  /tmp/{GHDL_ARCHIVE}" | sha256sum -c - && \\
            mkdir -p /opt/ghdl && \\
            tar -xzf /tmp/{GHDL_ARCHIVE} -C /opt/ghdl --strip-components=1 && \\
            rm -f /tmp/{GHDL_ARCHIVE} && \\
            python3 -m venv /opt/venv && \\
            python -m pip install --upgrade 'pip==25.2' 'setuptools==80.9.0' 'wheel==0.45.1' && \\
            python -m pip install \\
              'cocotb==2.0.1' \\
              'cocotb-test==0.2.6' \\
              'cocotbext-axi==0.1.26' \\
              'pytest==8.4.1' \\
              'pytest-xdist==3.8.0' \\
              'gitpython==3.1.45' \\
              'pyyaml==6.0.2'
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            python --version && \\
            pytest --version && \\
            cocotb-config --version && \\
            ghdl --version && \\
            printf 'puts [info patchlevel]\\n' | tclsh
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[SURF] prepare repository defaults at {base_commit}"
        ghdl --version
        python --version
        python -m pip check
        python -c 'import cocotb, cocotb_test, cocotbext.axi, pytest'
        test -f ruckus.tcl

        if [[ -f Makefile ]]; then
          if grep -q '/ruckus/system_ghdl.mk' Makefile; then
            test -f /workspace/ruckus/system_ghdl.mk
            make -n analysis >/dev/null
          elif grep -qE '^(syntax|import)[[:space:]]*:' Makefile; then
            make -n syntax >/dev/null
          fi
        fi
        """
    ).strip()


class SurfImageBase(ImageBase):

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
                _toolchain_install(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    "    git clone https://github.com/slaclab/ruckus.git /workspace/ruckus && \\\n"
                    f"    git -C /workspace/ruckus checkout --detach {RUCKUS_COMMIT} && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    "    test -f /workspace/ruckus/system_ghdl.mk"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class SurfImageDefault(ImageDefault):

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


class SurfTemplate(RepoTemplate):
    repo = REPO
    language = "vhdl"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return SurfImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return SurfImageDefault(self.get_profile(profile_name), task)


template = SurfTemplate()
