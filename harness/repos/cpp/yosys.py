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


REPO = "YosysHQ/yosys"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
PROFILES = {
    "gcc12-make": Profile(
        name="gcc12-make",
        image_name="hwe-yosys-gcc12:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc-12 g++-12 bison flex gawk pkg-config "
        "libreadline-dev tcl-dev libffi-dev zlib1g-dev "
        "libboost-system-dev libboost-python-dev libboost-filesystem-dev "
        "python3 python3-dev python3-venv python3-pip "
        "iverilog verilator z3 graphviz procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            CC=gcc-12 \\
            CXX=g++-12
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc-12 --version && \\
            g++-12 --version && \\
            bison --version && \\
            flex --version && \\
            python3 --version && \\
            iverilog -V && \\
            verilator --version && \\
            z3 --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        if [[ ! -f Makefile ]]; then
          echo "[Yosys] expected Makefile at {base_commit}" >&2
          exit 20
        fi

        make config-gcc
        printf 'CC := gcc-12\nCXX := g++-12\nCXXFLAGS += -include limits\n' >> Makefile.conf
        make -j8
        ./yosys -V
        test -x ./yosys
        test -x ./yosys-config
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        if [[ -f .gitmodules ]]; then
          git submodule sync --recursive
          git submodule update --init --recursive
        fi
        """
    ).strip()


def _prepared_snapshot_script() -> str:
    return dedent(
        f"""
        if [[ -e abc/.git ]]; then
          git -C abc rev-parse HEAD > abc/.gitcommit
        fi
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


class YosysImageBase(ImageBase):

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
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    "    apt-get install -y --no-install-recommends libfl-dev && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    "RUN ln -sf /usr/bin/gcc-12 /usr/local/bin/gcc && \\\n"
                    "    ln -sf /usr/bin/g++-12 /usr/local/bin/g++ && \\\n"
                    "    ln -sf /usr/bin/gcc-12 /usr/local/bin/cc && \\\n"
                    "    ln -sf /usr/bin/g++-12 /usr/local/bin/c++"
                ),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} fetch origin \\\n"
                    "      refs/pull/1557/head:refs/remotes/origin/pr/1557/head"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

class YosysImageDefault(ImageDefault):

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


class YosysTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return YosysImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return YosysImageDefault(self.get_profile(profile_name), task)


template = YosysTemplate()
