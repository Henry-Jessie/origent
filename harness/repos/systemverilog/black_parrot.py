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
    prepared_orphan_snapshot_stage,
)


REPO = "black-parrot/black-parrot"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"

# These selected historical base objects are accepted by GitHub's exact-object
# fetch but are no longer reachable from an advertised branch or tag.  Keep a
# private image ref for each so every candidate base remains checkoutable.
EXTRA_BASE_COMMITS = (
    "0273b45fb0bbb9a61bc5d01cc4a02f70325d9e8b",
    "0aa99ebb419f4ec7bd6fbf297deb2e1808043574",
    "0cd8ac64cd2b9951e24df8e54d866ec397478527",
    "1c8463c6da370ae6a4017539a8ae264ec919a7eb",
    "22a9658e41510611db376d2905fff3aa2434c08c",
    "2cad0fa127f51fa7f86a69f0e44a792b3d0b79f5",
    "317b3d8e6cc319db4ca25a9b6f5f56dce88d0be4",
    "35a4a491753cd63baffc4fa3803ee7c332c6884c",
    "3aec1a691d536dc163ab960adf48a9758686ab89",
    "5367168b3d4314ef05c4eae0d125c2ab48c3f997",
    "7b4b7649c035a75169b1b176472f000b08110e21",
    "80f3c773d1d4c17fd856628f0d948e9e283b01a5",
    "8a82f6fd473008ed3d719d6128fc7de8e1fef9a2",
    "8f848cc819339f6fc8acc9826f7152722ff6c775",
    "95cc0bbe36216378f7d37b844083602bff555832",
    "a9352b1496b3cba7d0d24802d233cdc7ced57ae9",
    "bc7bcfddaa9920b030ba91e911a603adb15e306c",
    "bfd10639ee4db8b699f01804b08001cb4e5a414e",
    "d3f85aa84701437e754a74583b45e8b4cee2a6ab",
    "d904d289b749b1393024de5245dc01029584f760",
    "e93ab317d2362d7dcd3305c01a806c6541d419f3",
    "f5893c8f93fd8bd543649fdad9d06c2b9835cf71",
    "fa2a29a4b20430382585fbb47cd7fe6ef52a0c02",
    "fae065203617911d27d274e73e34972092c966e2",
)

PROFILES = {
    "oss-sim-riscv": Profile(
        name="oss-sim-riscv",
        image_name="hwe-black-parrot-oss-sim-riscv:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils rsync "
        "make gcc g++ autoconf automake autotools-dev libtool "
        "flex bison byacc help2man perl python3 python-is-python3 "
        "python3-dev python3-venv python3-pip python3-yaml "
        "ccache pkg-config libfl2 libfl-dev zlib1g-dev libexpat1-dev "
        "libmpc-dev libmpfr-dev libgmp-dev libreadline-dev libffi-dev "
        "libsystemc-dev libgoogle-perftools-dev gawk texinfo gperf bc "
        "device-tree-compiler swig gettext-base uuid-dev cmake ninja-build "
        "numactl parallel procps less iverilog verilator "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            PYTHONUNBUFFERED=1
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            make --version && \
            gcc --version && \
            g++ --version && \
            python3 --version && \
            iverilog -V && \
            verilator --version && \
            riscv64-unknown-elf-gcc --version && \
            riscv64-unknown-elf-objcopy --version && \
            cmake --version && \
            autoconf --version && \
            bison --version && \
            flex --version && \
            dtc --version
        """
    ).strip()


def _historical_checkout_support() -> str:
    return dedent(
        """
        RUN git config --system \
              url.https://github.com/bespoke-silicon-group/basejump_stl.git.insteadOf \
              https://github.com/black-parrot/basejump_stl.git
        """
    ).strip()


def _clone_repository() -> str:
    commits = " ".join(EXTRA_BASE_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            cd {WORKDIR} && \
            extra_commits='{commits}' && \
            git fetch --no-tags origin $extra_commits && \
            for commit in $extra_commits; do \
              git cat-file -e "$commit^{{commit}}"; \
              git update-ref "refs/hwe/base/$commit" "$commit"; \
            done
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[BlackParrot] minimal default preparation for {base_commit}"
        make --version
        iverilog -V
        verilator --version
        riscv64-unknown-elf-gcc --version

        # Submodules are deliberately case-owned.  The 2019 bootstrap commits
        # have no root build flow, legacy commits have many expensive optional
        # submodules, and the modern flow needs only the libraries used by the
        # selected verification route.
        if [[ -f .gitmodules ]]; then
          git submodule sync
          git submodule status || true
        fi
        """
    ).strip()


def _checkout_source_with_history_stage(base_commit: str) -> str:
    # BlackParrot cases frequently need to initialize one pinned submodule in
    # their prepare script.  Retaining the original superproject metadata until
    # after preparation preserves those gitlinks and their module repositories.
    return dedent(
        f"""
        cd {shlex.quote(WORKDIR)}
        git checkout --force {shlex.quote(base_commit)}
        git config user.email setup@local.invalid
        git config user.name env-builder
        """
    ).strip()


class BlackParrotImageBase(ImageBase):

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
                _historical_checkout_support(),
                _clone_repository(),
                (
                    'LABEL org.opencontainers.image.source="https://github.com/'
                    f'{REPO}" org.hwebench.repository="{REPO}" '
                    'org.hwebench.profile="oss-sim-riscv"'
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class BlackParrotImageDefault(ImageDefault):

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
                + _checkout_source_with_history_stage(self.task.base_commit),
                setup_script.rstrip(),
                prepared_orphan_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class BlackParrotTemplate(RepoTemplate):
    repo = REPO
    language = "systemverilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return BlackParrotImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return BlackParrotImageDefault(self.get_profile(profile_name), task)


template = BlackParrotTemplate()
