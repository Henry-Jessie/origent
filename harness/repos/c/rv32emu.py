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
    prepared_snapshot_stage,
)


REPO = "sysprog21/rv32emu"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
RISCV_GCC_VERSION = "15.2.0-1"
RISCV_GCC_ARCHIVE = (
    f"xpack-riscv-none-elf-gcc-{RISCV_GCC_VERSION}-linux-x64.tar.gz"
)
RISCV_GCC_SHA256 = (
    "aaaa8060c914851a3e5ee1ba82cc3d6f80972f90638a05c6e823a37557a33758"
)
LLVM_APT_FINGERPRINT = "6084F3CF814B57C1CF12EFD515CF4D18AF4F7421"
PROFILES = {
    "gcc11-llvm17-18-riscv15": Profile(
        name="gcc11-llvm17-18-riscv15",
        image_name="hwe-rv32emu-gcc11-llvm17-18-rv15:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc g++ clang cmake ninja-build ccache "
        "autoconf automake libtool libtool-bin pkg-config "
        "bc bison flex gawk gettext texinfo "
        "libsdl2-dev libsdl2-mixer-dev device-tree-compiler "
        "libarchive-tools libncurses-dev libelf-dev libssl-dev libffi-dev "
        "libxml2-dev zlib1g-dev libzstd-dev "
        "python3 python3-dev python3-venv python3-pip "
        "python3-setuptools python3-wheel "
        "gnupg lsb-release gdb-multiarch strace valgrind procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            LC_ALL=C.UTF-8 \\
            LANG=C.UTF-8 \\
            PATH=/opt/riscv/bin:/usr/lib/llvm-18/bin:/usr/lib/llvm-17/bin:$PATH
        """
    ).strip()


def _llvm_install() -> str:
    return dedent(
        f"""
        RUN set -eux; \\
            curl -fsSL --retry 5 https://apt.llvm.org/llvm-snapshot.gpg.key \\
              -o /tmp/llvm.key; \\
            actual_fingerprint="$(gpg --batch --with-colons \\
              --import-options show-only --import /tmp/llvm.key 2>/dev/null | \\
              awk -F: '/^fpr:/ {{print $10; exit}}')"; \\
            test "$actual_fingerprint" = "{LLVM_APT_FINGERPRINT}"; \\
            gpg --dearmor < /tmp/llvm.key > /usr/share/keyrings/apt.llvm.org.gpg; \\
            echo "deb [signed-by=/usr/share/keyrings/apt.llvm.org.gpg] \\
              https://apt.llvm.org/jammy/ llvm-toolchain-jammy-17 main" \\
              > /etc/apt/sources.list.d/llvm-17.list; \\
            echo "deb [signed-by=/usr/share/keyrings/apt.llvm.org.gpg] \\
              https://apt.llvm.org/jammy/ llvm-toolchain-jammy-18 main" \\
              > /etc/apt/sources.list.d/llvm-18.list; \\
            apt-get -o Acquire::Check-Date=false update; \\
            apt-get install -y --no-install-recommends \\
              llvm-17 llvm-17-dev llvm-17-runtime clang-17 lld-17 \\
              llvm-18 llvm-18-dev llvm-18-runtime clang-18 lld-18; \\
            rm -f /tmp/llvm.key; \\
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _riscv_toolchain_install() -> str:
    url = (
        "https://github.com/xpack-dev-tools/riscv-none-elf-gcc-xpack/"
        f"releases/download/v{RISCV_GCC_VERSION}/{RISCV_GCC_ARCHIVE}"
    )
    return dedent(
        f"""
        RUN wget -q {url} -O /tmp/{RISCV_GCC_ARCHIVE} && \\
            echo "{RISCV_GCC_SHA256}  /tmp/{RISCV_GCC_ARCHIVE}" | \\
              sha256sum -c - && \\
            mkdir -p /opt/riscv && \\
            tar -xzf /tmp/{RISCV_GCC_ARCHIVE} \\
              -C /opt/riscv --strip-components=1 && \\
            for tool in /opt/riscv/bin/riscv-none-elf-*; do \\
              ln -s "$tool" \\
                "/usr/local/bin/riscv32-unknown-elf-${{tool##*riscv-none-elf-}}"; \\
            done && \\
            rm -f /tmp/{RISCV_GCC_ARCHIVE}
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc --version && \\
            clang-17 --version && \\
            clang-18 --version && \\
            llvm-config-17 --version && \\
            llvm-config-18 --version && \\
            riscv-none-elf-gcc --version && \\
            riscv32-unknown-elf-gcc --version && \\
            python3 --version && \\
            dtc --version && \\
            sdl2-config --version && \\
            pkg-config --modversion SDL2_mixer
        """
    ).strip()


def _clone_repository() -> str:
    return dedent(
        f"""
        RUN mkdir -p /workspace && \\
            git clone https://github.com/{REPO}.git {WORKDIR} && \\
            cd {WORKDIR} && \\
            git fetch --no-tags origin \\
              '+refs/pull/*/head:refs/remotes/origin/pull/*'
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[rv32emu] default preparation at {base_commit}"
        gcc --version
        llvm-config-17 --version
        llvm-config-18 --version
        riscv-none-elf-gcc --version

        if [[ -f mk/kconfig.mk && -d configs ]]; then
          make defconfig
          make -j8
        else
          make ENABLE_SDL=0 -j8
        fi
        test -x build/rv32emu
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        git clean -ffdx
        git submodule sync --recursive
        """
    ).strip()


def _replace_source_git_history() -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        find . -mindepth 2 -name .git -exec rm -rf {{}} +
        rm -rf .git
        git init --quiet
        git config user.email setup@local.invalid
        git config user.name env-builder
        git config gc.auto 0
        git add -A -- .
        git commit --quiet -m "source baseline snapshot"
        """
    ).strip()


class Rv32emuImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    "    apt-get install -y --no-install-recommends "
                    f"{_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                _llvm_install(),
                _riscv_toolchain_install(),
                _toolchain_probe(),
                _clone_repository(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class Rv32emuImageDefault(ImageDefault):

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
                _replace_source_git_history(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class Rv32emuTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return Rv32emuImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return Rv32emuImageDefault(self.get_profile(profile_name), task)


template = Rv32emuTemplate()
