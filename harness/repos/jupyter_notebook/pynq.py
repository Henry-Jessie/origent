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


REPO = "Xilinx/PYNQ"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"

# PR 1383 names an otherwise unreachable historical base.  Keep it in the
# repository image so every admitted candidate can be checked out by SHA.
EXTRA_BASE_COMMITS = (
    "5fc0ff561f4935c96ca36911ebbc7db2135abf23",
)

PROFILES = {
    "py38-gnu-hdl": Profile(
        name="py38-gnu-hdl",
        image_name="hwe-pynq-py38-gnu-hdl:v1",
        base_image="python:3.8-bookworm",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils procps less "
        "make gcc g++ pkg-config libc6-dev libffi-dev libssl-dev "
        "tcl iverilog graphviz libgraphviz-dev"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            PIP_DISABLE_PIP_VERSION_CHECK=1 \
            PIP_ROOT_USER_ACTION=ignore \
            PYTHONUNBUFFERED=1 \
            PYNQ_BUILD_ARCH=x86_64 \
            MPLBACKEND=Agg
        """
    ).strip()


def _python_packages() -> str:
    # Python 3.8 is deliberate: it retains asyncio/distutils APIs used by the
    # 2017 tree while satisfying the declared floor of the 2022 tree.  Pins
    # avoid newer packages which dropped Python 3.8 or removed numpy aliases
    # used by historical PYNQ code.
    return (
        "'pip<25' 'setuptools<70' 'wheel<0.46' "
        "'pytest<8' 'pytest-cov<5' 'numpy<1.24' 'cffi<2' "
        "'pandas<2' 'Pillow<11' 'PyYAML<7' 'lxml<6' 'protobuf<5' "
        "'psutil<7' 'ipython<9' 'nbformat<6' 'nbclient<0.9' "
        "'pygraphviz<2' 'pyeda<1' 'pynqmetadata==0.1.9' 'pynqutils==0.1.2'"
    )


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            python --version && \
            python -m pip --version && \
            pytest --version && \
            gcc --version && \
            g++ --version && \
            make --version && \
            iverilog -V && \
            printf 'puts [info patchlevel]\\n' | tclsh && \
            dot -V
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[PYNQ] prepare portable Python/test path for {base_commit}"
        repo_python="$PWD"
        if [[ -d python/pynq ]]; then
          repo_python="$PWD/python"
          if [[ ! -e "$repo_python/pynq/bitstream/base.tcl" && -d Pynq-Z1/bitstream ]]; then
            ln -s ../../Pynq-Z1/bitstream "$repo_python/pynq/bitstream"
          fi
          if [[ ! -e /usr/lib/libsds_lib.so ]]; then
            echo 'void hwe_pynq_stub(void){{}}' | gcc -shared -fPIC -x c - -o /usr/lib/libsds_lib.so
          fi
        fi
        test -d "$repo_python/pynq"
        site_dir="$(python -c 'import site; print(site.getsitepackages()[0])')"
        echo "$repo_python" > "$site_dir/pynq-hwe.pth"
        python -m pytest --version
        python -c 'import cffi, nbformat, numpy, pynqmetadata, pynqutils; print("[PYNQ] portable dependencies ready")'
        """
    ).strip()


class PynqImageBase(ImageBase):

    def dockerfile(self) -> str:
        extra_fetches = " && \\\n    ".join(
            f"git fetch --no-tags origin {commit}" for commit in EXTRA_BASE_COMMITS
        )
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
                f"RUN python -m pip install --upgrade {_python_packages()}",
                _toolchain_probe(),
                dedent(
                    f"""
                    RUN mkdir -p /workspace && \\
                        git clone https://github.com/{REPO}.git {self.workdir} && \\
                        cd {self.workdir} && \\
                        {extra_fetches} && \\
                        git cat-file -e {EXTRA_BASE_COMMITS[0]}^{{commit}}
                    """
                ).strip(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class PynqImageDefault(ImageDefault):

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


class PynqTemplate(RepoTemplate):
    repo = REPO
    language = "jupyter_notebook"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return PynqImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return PynqImageDefault(self.get_profile(profile_name), task)


template = PynqTemplate()
