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


REPO = "riscv-collab/riscv-openocd"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
JIMTCL_URL = "https://github.com/msteveb/jimtcl.git"
PROFILES = {
    "gcc11-autotools": Profile(
        name="gcc11-autotools",
        image_name="hwe-riscv-openocd-gcc11-autotools:v2",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc g++ autoconf automake libtool libtool-bin pkg-config "
        "texinfo gettext flex bison cmake ninja-build "
        "python3 python3-dev python3-venv python3-pip "
        "gdb valgrind strace lcov gcovr sparse "
        "libusb-1.0-0-dev libusb-dev libftdi1-dev libhidapi-dev "
        "libcapstone-dev libgpiod-dev libjaylink-dev libjim-dev "
        "gcc-riscv64-unknown-elf qemu-system-misc procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            LANG=C.UTF-8 \\
            LC_ALL=C.UTF-8 \\
            CC=gcc \\
            CXX=g++
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc --version && \\
            g++ --version && \\
            autoconf --version && \\
            automake --version && \\
            libtoolize --version && \\
            make --version && \\
            pkg-config --version && \\
            riscv64-unknown-elf-gcc --version && \\
            qemu-system-riscv64 --version && \\
            python3 --version
        """
    ).strip()


def _checkout_with_jimtcl_stage(base_commit: str) -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        git checkout --force {base_commit}

        if git ls-files --stage -- jimtcl | grep -q '^160000 '; then
            git submodule init -- jimtcl
            git config submodule.jimtcl.url {JIMTCL_URL}
            git submodule update --recursive -- jimtcl
        fi

        rm -rf .git
        rm -f jimtcl/.git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -m "source baseline snapshot"
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[riscv-openocd] prepare {base_commit}"
        ./bootstrap nosubmodule
        configure_args=(
            --disable-werror
            --enable-internal-jimtcl
            --disable-internal-libjaylink
            --disable-jlink
        )
        if ./configure --help | grep -q -- '--enable-dummy'; then
            configure_args+=(--enable-dummy)
            export CFLAGS="${{CFLAGS:-}} -fcommon"
        fi
        ./configure "${{configure_args[@]}}"
        make -j8
        test -x ./src/openocd
        ./src/openocd --version
        """
    ).strip()


class RiscvOpenocdImageBase(ImageBase):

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
                'LABEL org.hwe-bench.repo="riscv-collab/riscv-openocd"',
                'LABEL org.hwe-bench.profile="gcc11-autotools"',
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class RiscvOpenocdImageDefault(ImageDefault):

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
                + _checkout_with_jimtcl_stage(self.task.base_commit),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class RiscvOpenocdTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return RiscvOpenocdImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return RiscvOpenocdImageDefault(self.get_profile(profile_name), task)


template = RiscvOpenocdTemplate()
