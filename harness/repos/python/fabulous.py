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


REPO = "FPGA-Research/FABulous"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-py311": Profile(
        name="legacy-py311",
        image_name="hwe-fabulous-legacy-py311:v1",
        base_image="python:3.11-bookworm",
        workdir=WORKDIR,
    ),
    "modern-py312": Profile(
        name="modern-py312",
        image_name="hwe-fabulous-modern-py312:v1",
        base_image="python:3.12-bookworm",
        workdir=WORKDIR,
    ),
}


def _base_os_packages(profile_name: str) -> str:
    packages = (
        "git ca-certificates bash curl wget jq patch openssh-client "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc g++ cmake ninja-build pkg-config swig graphviz "
        "iverilog verilator ghdl yosys z3 procps less"
    )
    if profile_name == "modern-py312":
        packages += " nix-bin"
    return packages


def _runtime_env(profile_name: str) -> str:
    lines = [
        "ENV GIT_LFS_SKIP_SMUDGE=1 \\",
        "    GIT_TERMINAL_PROMPT=0 \\",
        "    PIP_DISABLE_PIP_VERSION_CHECK=1 \\",
        "    PIP_ROOT_USER_ACTION=ignore \\",
        "    PYTHONUNBUFFERED=1 \\",
        "    UV_LINK_MODE=copy",
    ]
    if profile_name == "modern-py312":
        lines[-1] += " \\"
        lines.extend(
            [
                "    UV_PROJECT_ENVIRONMENT=/opt/fabulous-venv \\",
                "    VIRTUAL_ENV=/opt/fabulous-venv \\",
                "    BASH_ENV=/etc/profile.d/fabulous-venv.sh \\",
                "    PATH=/opt/fabulous-venv/bin:$PATH",
            ]
        )
    return "\n".join(lines)


def _toolchain_probe(profile_name: str) -> str:
    commands = [
        "git --version",
        "python --version",
        "gcc --version",
        "g++ --version",
        "cmake --version",
        "iverilog -V",
        "verilator --version",
        "ghdl --version",
        "yosys -V",
        "z3 --version",
    ]
    if profile_name == "modern-py312":
        commands.extend(["uv --version", "nix --version"])
    return "RUN " + " && \\\n    ".join(commands)


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-py311":
        return dedent(
            f"""
            echo "[FABulous] prepare legacy Python tree {base_commit}"
            if grep -q 'requires-python = ">=3.12"' pyproject.toml 2>/dev/null; then
              echo "[FABulous] Python 3.12 commit assigned to legacy profile" >&2
              exit 20
            fi

            python -m pip install --upgrade 'pip<26' 'setuptools<76' wheel
            python -m pip install 'numpy==1.23.5' 'fasm==0.0.2.post88' docker loguru python-dotenv pytest pytest-mock
            if [[ -d FABulous ]] && grep -q 'setuptools.build_meta' pyproject.toml 2>/dev/null; then
              python -m pip install --no-build-isolation --no-deps -e .
            fi
            python -c 'import fasm, numpy; print(numpy.__version__)'
            """
        ).strip()

    return dedent(
        f"""
        echo "[FABulous] prepare modern Python tree {base_commit}"
        grep -q 'requires-python = ">=3.12"' pyproject.toml
        python --version
        uv --version
        if [[ -f uv.lock ]]; then
          uv sync --group dev
        else
          python -m pip install --upgrade pip setuptools wheel
          # fasm 0.0.2.post88 builds its optional Cython extension from source
          # on Python 3.12; install the build dependency before resolving the
          # repository's fasm>=0.0.2 requirement.
          python -m pip install Cython
          python -m pip install -e . pytest pytest-mock cocotb
        fi
        python -c 'import FABulous' 2>/dev/null || python -c 'import fabulous'
        """
    ).strip()


class FabulousImageBase(ImageBase):

    def dockerfile(self) -> str:
        setup = []
        if self.profile.name == "modern-py312":
            setup.extend(
                [
                    (
                        "RUN mkdir -p /etc/nix && \\\n    printf 'experimental-features = nix-command flakes\\n' "
                        "> /etc/nix/nix.conf"
                    ),
                    (
                        "RUN python -m venv /opt/fabulous-venv && \\\n"
                        "    /opt/fabulous-venv/bin/python -m pip install --no-cache-dir Cython && \\\n"
                        "    printf 'export PATH=/opt/fabulous-venv/bin:$PATH\\n' "
                        "> /etc/profile.d/fabulous-venv.sh"
                    ),
                ]
            )
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(self.profile.name),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages(self.profile.name)} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                "RUN python -m pip install --no-cache-dir uv",
                *setup,
                _toolchain_probe(self.profile.name),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone --no-single-branch https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class FabulousImageDefault(ImageDefault):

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
            self.profile.name,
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


class FabulousTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return FabulousImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return FabulousImageDefault(self.get_profile(profile_name), task)


template = FabulousTemplate()
