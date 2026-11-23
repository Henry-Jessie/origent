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


REPO = "pulp-platform/common_cells"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
BENDER_VERSION = "0.32.1"
BENDER_SHA256 = (
    "59a36723b056a06b266dc68d4ceedcd0aa17a1c096e8c2ea512af264ff6a13f6"
)
VERILATOR_VERSION = "5.032"
VERILATOR_ARCHIVE = f"verilator-{VERILATOR_VERSION}.tar.gz"
VERILATOR_SHA256 = (
    "5a262564b10be8bdb31ff4fb67d77bcf5f52fc1b4e6c88d5ca3264fb481f1e41"
)
PROFILES = {
    "bender-v032-verilator": Profile(
        name="bender-v032-verilator",
        image_name="hwe-common-cells-bender-v032-verilator:v2",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc g++ build-essential pkg-config autoconf flex bison libfl-dev "
        "help2man perl zlib1g-dev "
        "python3 python3-venv python3-pip "
        "iverilog yosys z3 procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            BENDER_NONINTERACTIVE=1 \
            PATH=/opt/verilator/bin:$PATH
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            gcc --version && \
            g++ --version && \
            make --version && \
            python3 --version && \
            bender --version && \
            iverilog -V && \
            verilator --version && \
            yosys -V && \
            z3 --version
        """
    ).strip()


def _verilator_install() -> str:
    url = (
        "https://github.com/verilator/verilator/archive/refs/tags/"
        f"v{VERILATOR_VERSION}.tar.gz"
    )
    return dedent(
        f"""
        RUN curl -L --fail --retry 4 --retry-all-errors {url} \\
              -o /tmp/{VERILATOR_ARCHIVE} && \\
            echo "{VERILATOR_SHA256}  /tmp/{VERILATOR_ARCHIVE}" | sha256sum -c - && \\
            tar -xzf /tmp/{VERILATOR_ARCHIVE} -C /tmp && \\
            cd /tmp/verilator-{VERILATOR_VERSION} && \\
            autoconf && \\
            ./configure --prefix=/opt/verilator && \\
            make -j8 && \\
            make install && \\
            rm -rf /tmp/{VERILATOR_ARCHIVE} /tmp/verilator-{VERILATOR_VERSION}
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        if [[ ! -f Bender.yml ]]; then
          echo "[common_cells] expected Bender.yml at {base_commit}" >&2
          exit 20
        fi

        bender checkout
        bender packages >/tmp/common_cells-bender-packages.txt
        test -s /tmp/common_cells-bender-packages.txt
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        git checkout --force {base_commit}
        """
    ).strip()


def _prepared_snapshot_script() -> str:
    return dedent(
        f"""
        find . -mindepth 2 -name .git -exec rm -rf {{}} +

        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit --allow-empty -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class CommonCellsImageBase(ImageBase):

    def dockerfile(self) -> str:
        bender_asset = "bender-x86_64-unknown-linux-gnu.tar.xz"
        bender_url = (
            "https://github.com/pulp-platform/bender/releases/download/"
            f"v{BENDER_VERSION}/{bender_asset}"
        )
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
                    f"RUN curl -fsSL {bender_url} -o /tmp/{bender_asset} && \\\n"
                    f"    echo '{BENDER_SHA256}  /tmp/{bender_asset}' | sha256sum -c - && \\\n"
                    f"    tar -xJf /tmp/{bender_asset} -C /tmp && \\\n"
                    "    install -m 0755 "
                    "/tmp/bender-x86_64-unknown-linux-gnu/bender "
                    "      /usr/local/bin/bender && \\\n"
                    f"    rm -rf /tmp/{bender_asset} /tmp/bender-x86_64-unknown-linux-gnu"
                ),
                _verilator_install(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone --no-single-branch https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} fetch origin "
                    "      refs/pull/235/head:refs/remotes/origin/pr/235/head "
                    "      refs/pull/293/head:refs/remotes/origin/pr/293/head && \\\n"
                    f"    git -C {self.workdir} fetch origin "
                    "      2a8707fcd0bbda93b815fd9116f4c0eddade1766:"
                    "refs/remotes/origin/hwe/base-2a8707fcd0bbda93b815fd9116f4c0eddade1766"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class CommonCellsImageDefault(ImageDefault):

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
                "#!/usr/bin/env bash\nset -euo pipefail",
                _checkout_source_script(self.task.base_commit),
                setup_script.rstrip(),
                _prepared_snapshot_script(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class CommonCellsTemplate(RepoTemplate):
    repo = REPO
    language = "systemverilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return CommonCellsImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return CommonCellsImageDefault(self.get_profile(profile_name), task)


template = CommonCellsTemplate()
