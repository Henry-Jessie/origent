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


REPO = "earlephilhower/arduino-pico"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
ARDUINO_IDE_VERSION = "1.8.19"
ARDUINO_IDE_SHA256 = (
    "eb68bddc1d1c0120be2fca1350a03ee34531cf37f51847b21210b6e70545bc9b"
)
ARDUINO_CLI_VERSION = "1.3.1"
ARDUINO_CLI_SHA256 = (
    "376428d7d45be640c00812a71612e1742edc2f5f9ee3742a2d6da7870e079588"
)
# These selected bases are valid upstream commits but are no longer reachable
# from an advertised branch or tag, so an ordinary full clone omits them.
DANGLING_BASE_COMMITS = (
    "64adae9bfad8b8962a0533863741ed4f7fe34979",
    "6775f9898affd2959a0c0f2c77da709e4edac999",
)
PROFILES = {
    "pqt-linux-x86_64": Profile(
        name="pqt-linux-x86_64",
        image_name="hwe-arduino-pico-pqt-linux:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc g++ clang cmake ninja-build ccache "
        "autoconf automake libtool libtool-bin pkg-config "
        "python3 python3-dev python3-venv python3-pip "
        "python3-setuptools python3-wheel python-is-python3 "
        "astyle codespell "
        "libncurses5 libtinfo5 libusb-1.0-0 libusb-1.0-0-dev libudev1 "
        "gcc-arm-none-eabi gcc-riscv64-unknown-elf gdb-multiarch "
        "procps strace valgrind"
    )


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            LC_ALL=C.UTF-8 \\
            LANG=C.UTF-8 \\
            ARDUINO_IDE_PATH=/opt/arduino \\
            ARDUINO_DIRECTORIES_DATA=/opt/arduino-cli/data \\
            ARDUINO_DIRECTORIES_DOWNLOADS=/opt/arduino-cli/downloads \\
            ARDUINO_DIRECTORIES_USER=/opt/arduino-cli/user \\
            PATH=/opt/arduino:/usr/local/bin:$PATH
        """
    ).strip()


def _arduino_tooling_install() -> str:
    ide_url = (
        "https://downloads.arduino.cc/"
        f"arduino-{ARDUINO_IDE_VERSION}-linux64.tar.xz"
    )
    cli_archive = f"arduino-cli_{ARDUINO_CLI_VERSION}_Linux_64bit.tar.gz"
    cli_url = f"https://downloads.arduino.cc/arduino-cli/{cli_archive}"
    return dedent(
        f"""
        RUN curl -fsSL --retry 5 {ide_url} -o /tmp/arduino-ide.tar.xz && \\
            echo "{ARDUINO_IDE_SHA256}  /tmp/arduino-ide.tar.xz" | sha256sum -c - && \\
            tar -xJf /tmp/arduino-ide.tar.xz -C /opt && \\
            ln -s /opt/arduino-{ARDUINO_IDE_VERSION} /opt/arduino && \\
            curl -fsSL --retry 5 {cli_url} -o /tmp/{cli_archive} && \\
            echo "{ARDUINO_CLI_SHA256}  /tmp/{cli_archive}" | sha256sum -c - && \\
            tar -xzf /tmp/{cli_archive} -C /usr/local/bin arduino-cli && \\
            mkdir -p /opt/arduino-cli/data /opt/arduino-cli/downloads \\
              /opt/arduino-cli/user /opt/arduino/hardware/pico && \\
            rm -f /tmp/arduino-ide.tar.xz /tmp/{cli_archive}
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc --version && \\
            g++ --version && \\
            clang --version && \\
            cmake --version && \\
            ninja --version && \\
            python3 --version && \\
            /opt/arduino/arduino-builder -version && \\
            arduino-cli version && \\
            arm-none-eabi-gcc --version && \\
            riscv64-unknown-elf-gcc --version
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


def _flatten_and_snapshot_source_script() -> str:
    return dedent(
        f"""
        cd {WORKDIR}

        # The evaluator snapshot is intentionally self-contained. Flatten the
        # case-selected submodules before replacing repository history with the
        # prepared baseline used by the four fresh validation containers.
        find {WORKDIR} -mindepth 2 -name .git -print0 | xargs -0 -r rm -rf
        rm -rf .git
        git init --quiet
        git config user.email setup@local.invalid
        git config user.name env-builder
        git config gc.auto 0
        git add -A -- .
        git commit --quiet -m "source and preparation baseline snapshot"
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[arduino-pico] install commit-pinned pqt tools at {base_commit}"
        test -f platform.txt
        test -f boards.txt
        test -f package/package_pico_index.template.json
        test -x tools/get.py
        test -f libraries/rp2040/examples/Fade/Fade.ino

        # These are the only submodules required by the historical generic Fade
        # compile. Case-owned preparation should initialize additional gitlinks
        # only when its selected target needs them.
        git submodule update --init --jobs 8 ArduinoCore-API pico-sdk
        git -C pico-sdk submodule update --init --jobs 8 \
          lib/lwip lib/tinyusb lib/cyw43-driver
        if git -C pico-sdk ls-tree HEAD lib/btstack | grep -q '^160000 '; then
          git -C pico-sdk submodule update --init --jobs 8 lib/btstack
        fi
        mkdir -p /opt/arduino/hardware/pico
        ln -sfn {WORKDIR} /opt/arduino/hardware/pico/rp2040
        (cd tools && python3 get.py)

        rm -rf /tmp/arduino-pico-profile-build
        mkdir -p /tmp/arduino-pico-profile-build
        /opt/arduino/arduino-builder \\
          -compile -logger=human \\
          -hardware /opt/arduino/hardware \\
          -tools /opt/arduino/tools-builder \\
          -tools /opt/arduino/hardware/tools/avr \\
          -built-in-libraries /opt/arduino/libraries \\
          -libraries {WORKDIR}/libraries \\
          -fqbn pico:rp2040:rpipico \\
          -ide-version 10819 \\
          -build-path /tmp/arduino-pico-profile-build \\
          {WORKDIR}/libraries/rp2040/examples/Fade/Fade.ino
        test -f /tmp/arduino-pico-profile-build/Fade.ino.elf
        rm -rf /tmp/arduino-pico-profile-build
        """
    ).strip()


class ArduinoPicoImageBase(ImageBase):

    def dockerfile(self) -> str:
        dangling_bases = " ".join(DANGLING_BASE_COMMITS)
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
                _arduino_tooling_install(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} fetch --no-tags origin {dangling_bases} && \\\n"
                    f"    ln -sfn {self.workdir} /opt/arduino/hardware/pico/rp2040"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class ArduinoPicoImageDefault(ImageDefault):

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
                _flatten_and_snapshot_source_script(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class ArduinoPicoTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return ArduinoPicoImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return ArduinoPicoImageDefault(self.get_profile(profile_name), task)


template = ArduinoPicoTemplate()
