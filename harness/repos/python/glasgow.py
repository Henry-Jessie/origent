from __future__ import annotations

import shlex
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


REPO = "GlasgowEmbedded/glasgow"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"

# The candidate history has three durable environment epochs. The original
# two-file Migen prototype and setuptools releases share Python 3.9;
# PDM/PEP-517 releases split between Python 3.11-compatible and Python 3.13
# dependency eras.
PROFILES = {
    "legacy-setuptools-py39": Profile(
        name="legacy-setuptools-py39",
        image_name="hwe-glasgow-legacy-setuptools-py39:v1",
        base_image="python:3.9-bookworm",
        workdir=WORKDIR,
    ),
    "pdm-py311": Profile(
        name="pdm-py311",
        image_name="hwe-glasgow-pdm-py311:v1",
        # Some Python-3.11-compatible commits already use C23 firmware and
        # therefore need the SDCC 4.5 package provided by Debian Trixie.
        base_image="python:3.11-trixie",
        workdir=WORKDIR,
    ),
    "pdm-py313": Profile(
        name="pdm-py313",
        image_name="hwe-glasgow-pdm-py313:v1",
        # Debian Trixie carries SDCC 4.5, required by Glasgow's C23 firmware
        # epoch (from July 2025 onward), while retaining the CPython 3.13
        # runtime required by the software package.
        base_image="python:3.13-trixie",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        """
        ENV DEBIAN_FRONTEND=noninteractive \\
            GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1
        """
    ).strip()


def _os_install() -> str:
    packages = (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip zip "
        "tar gzip bzip2 file findutils make gcc g++ pkg-config libffi-dev sdcc "
        "libusb-1.0-0-dev yosys iverilog verilator procps less"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \\
            apt-get install -y --no-install-recommends {packages} && \\
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            python --version && \\
            python-config --includes && \\
            gcc --version && \\
            g++ --version && \\
            yosys --version && \\
            iverilog -V && \\
            verilator --version
        """
    ).strip()


def _default_prepare(profile_name: str) -> str:
    if profile_name == "legacy-setuptools-py39":
        return dedent(
            """
            if test -f software/setup.py; then
            echo "[glasgow] prepare setuptools-era software tree"
            python -m pip install --no-cache-dir 'pip<25' 'setuptools<70' wheel setuptools_scm
            python -m pip install --no-cache-dir -e ./software
            # Setuptools-era Glasgow points at an unversioned Amaranth git
            # dependency.  The historical API used by these trees is the
            # 0.4.x line; pin it after the editable install so a current
            # checkout of Amaranth does not silently break old applets.
            if test -f software/pyproject.toml && grep -q 'git+https://github.com/amaranth-lang/amaranth' software/pyproject.toml; then
              python -m pip install --no-cache-dir 'amaranth==0.4.2'
            fi
            python -c 'import glasgow.cli; print("glasgow.cli import OK")'
            else
              echo "[glasgow] prepare original Migen prototype"
              test -f gateware/mpsse.py
              python -m pip install --no-cache-dir migen
              python - <<'PY'
            import migen
            print("migen", getattr(migen, "__file__", "loaded"))
            PY
            fi
            """
        ).strip()
    return dedent(
        """
        echo "[glasgow] prepare PDM-era software tree"
        test -f software/pyproject.toml
        python -m pip install --no-cache-dir --upgrade pip setuptools wheel pdm-backend
        python -m pip install --no-cache-dir --no-build-isolation -e ./software
        if grep -q 'git+https://github.com/amaranth-lang/amaranth' software/pyproject.toml; then
          python -m pip install --no-cache-dir 'amaranth==0.4.2'
        fi
        python -c 'import glasgow.cli; print("glasgow.cli import OK")'
        """
    ).strip()


def _checkout_source_stage(*, workdir: str, base_commit: str) -> str:
    """Checkout a candidate and materialize its firmware dependency if present."""
    return f"""
cd {shlex.quote(workdir)}
git checkout --force {shlex.quote(base_commit)}
if test -f .gitmodules && git ls-files -s vendor/libfx2 | grep -q '^160000'; then
  git submodule update --init --recursive -- vendor/libfx2
fi

rm -rf .git
git init
git config user.email setup@local.invalid
git config user.name env-builder
git add -A -- .
git commit -m "source baseline snapshot"
""".strip()


class GlasgowImageBase(ImageBase):
    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                _runtime_env(),
                _os_install(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class GlasgowImageDefault(ImageDefault):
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
        setup_script = self.task.prepare_script.strip() or _default_prepare(
            self.profile.name
        )
        body = "\n\n".join(
            [
                "#!/usr/bin/env bash\nset -euo pipefail\n\n"
                + _checkout_source_stage(
                    workdir=self.workdir,
                    base_commit=self.task.base_commit,
                ),
                setup_script,
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class GlasgowTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return GlasgowImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return GlasgowImageDefault(self.get_profile(profile_name), task)


template = GlasgowTemplate()
