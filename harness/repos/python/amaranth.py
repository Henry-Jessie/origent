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


REPO = "amaranth-lang/amaranth"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "unified-py311": Profile(
        name="unified-py311",
        image_name="hwe-amaranth-py311:v1",
        base_image="python:3.11-bookworm",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1 \\
            AMARANTH_USE_YOSYS=system \\
            YOSYS=yowasp-yosys \\
            SMTBMC=yowasp-yosys-smtbmc
        """
    ).strip()


def _os_install() -> str:
    packages = (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip zip "
        "tar gzip bzip2 file findutils make gcc g++ pkg-config procps less "
        "iverilog verilator yosys z3 boolector"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \\
            apt-get install -y --no-install-recommends {packages} && \\
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _python_toolchain_install() -> str:
    return dedent(
        """
        RUN python -m pip install --upgrade \\
              'pip<26' \\
              'setuptools<76' \\
              wheel \\
              'setuptools_scm<8' \\
              'pdm-backend~=2.3.0' \\
              'coverage<8' \\
              'yowasp-yosys>=0.40'
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            python --version && \\
            python -m pip --version && \\
            gcc --version && \\
            iverilog -V && \\
            verilator --version && \\
            yosys -V && \\
            yowasp-yosys -V && \\
            z3 --version && \\
            boolector --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[amaranth] prepare unified Python environment {base_commit}"
        test -f setup.py -o -f pyproject.toml
        test -d nmigen -o -d amaranth
        if test -f pyproject.toml && grep -q '^\[tool\.pdm\.version\]' pyproject.toml; then
          PDM_BUILD_SCM_VERSION=0.0.0 python -m pip install --no-build-isolation --editable .
        else
          python -m pip install --no-build-isolation --editable .
        fi
        if test -d amaranth; then
          python -c 'import amaranth; print(amaranth.__version__)'
        else
          python -c 'import nmigen; print(nmigen.__version__)'
        fi
        """
    ).strip()


class AmaranthImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                _os_install(),
                _python_toolchain_install(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class AmaranthImageDefault(ImageDefault):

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
            self.task.base_commit,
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


class AmaranthTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return AmaranthImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return AmaranthImageDefault(self.get_profile(profile_name), task)


template = AmaranthTemplate()
