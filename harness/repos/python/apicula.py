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


REPO = "YosysHQ/apicula"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"

# Apicula's Python package has one practical runtime epoch.  Its generated
# database format and third-party dependencies changed several times, but the
# source-level pack/unpack and parser APIs remain usable on one current Python
# image when preparation installs the dependency superset and handles the old
# root-script layout.
PROFILES = {
    "python311-yowasp": Profile(
        name="python311-yowasp",
        image_name="hwe-apicula-python311-yowasp:v2",
        base_image="python:3.11-bookworm",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils "
        "unzip zip tar gzip bzip2 file findutils make gcc g++ pkg-config "
        "python3-dev python3-venv libffi-dev xxd procps less"
    )


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1 \\
            GOWINHOME=/opt/gowin \\
            PYTHONPATH={WORKDIR}:{WORKDIR}/apycula
        """
    ).strip()


def _python_dependencies() -> str:
    # Keep the historical superset in the base image.  The package dropped
    # pandas/Pillow/openpyxl and moved from crcmod/crc to fastcrc/msgspec over
    # time; installing all lightweight variants lets case-owned preparation
    # work against any selected base commit without baking case logic here.
    return (
        "numpy==1.26.4 'pandas<3' pillow openpyxl crcmod crc msgspec fastcrc msgpack cattrs "
        "setuptools_scm"
    )


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            python --version && \\
            python -c "import numpy, msgspec, fastcrc; print('python deps: ok')" && \\
            yowasp-yosys -V && \\
            yowasp-nextpnr-gowin --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[apicula] preparing Python source at {base_commit}"
        test -d apycula || test -f gowin_pack.py
        if [[ -f setup.py ]]; then
          python -m pip install --no-build-isolation -e .
          python -c "import apycula; print('apycula package import: ok')"
          python -m compileall -q apycula
        else
          test -f gowin_pack.py
          python -m py_compile *.py
          echo "apicula root-script layout: ok"
        fi
        """
    ).strip()


class ApiculaImageBase(ImageBase):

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
                (
                    "RUN python -m pip install --no-cache-dir "
                    f"{_python_dependencies()} "
                    "yowasp-yosys==0.68.0.0.post1208 && \\\n"
                    "    python -m pip install --no-cache-dir --no-deps "
                    "yowasp-nextpnr-gowin==0.7.0.177.post611 && \\\n"
                    "    ln -sf /usr/local/bin/yowasp-yosys /usr/local/bin/yosys && \\\n"
                    "    ln -sf /usr/local/bin/yowasp-nextpnr-gowin /usr/local/bin/nextpnr-himbaechel"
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


class ApiculaImageDefault(ImageDefault):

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


class ApiculaTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return ApiculaImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return ApiculaImageDefault(self.get_profile(profile_name), task)


template = ApiculaTemplate()
