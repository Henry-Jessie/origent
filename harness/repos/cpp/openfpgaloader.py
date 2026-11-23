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


REPO = "trabucayre/openFPGALoader"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_IMAGE = "ubuntu:22.04"
PROFILES = {
    "cmake-ninja": Profile(
        name="cmake-ninja",
        image_name="hwe-openfpgaloader-cmake-ninja:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "bash binutils build-essential ca-certificates cmake coreutils curl file "
        "findutils git gzip jq libftdi1-dev libgpiod-dev libhidapi-dev "
        "libudev-dev libusb-1.0-0-dev make netcat-openbsd ninja-build patch "
        "pkg-config procps python3 python3-pip python3-yaml sed tar util-linux "
        "xz-utils zlib1g-dev"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV LANG=C.UTF-8 \
            LC_ALL=C.UTF-8 \
            TZ=UTC \
            GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CMAKE_GENERATOR=Ninja
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            gcc --version && \
            g++ --version && \
            cmake --version && \
            ninja --version && \
            pkg-config --version && \
            python3 --version
        """
    ).strip()


def _clone_repository() -> str:
    return dedent(
        f"""
        RUN mkdir -p /workspace && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            git -C {WORKDIR} config gc.auto 0
        """
    ).strip()


def _profile_setup_script() -> str:
    return dedent(
        f"""
        echo "[openFPGALoader] configure and build default baseline"
        cd {WORKDIR}
        rm -rf build
        cmake -S . -B build \
          -DCMAKE_BUILD_TYPE=RelWithDebInfo
        cmake --build build --parallel 8
        test -x build/openFPGALoader
        build/openFPGALoader --help >/tmp/openfpgaloader-help.txt
        grep -q "openFPGALoader" /tmp/openfpgaloader-help.txt
        """
    ).strip()


class OpenFPGALoaderImageBase(ImageBase):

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
                _clone_repository(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class OpenFPGALoaderImageDefault(ImageDefault):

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
        setup_script = self.task.prepare_script.strip() or _profile_setup_script()
        body = "\n\n".join(
            [
                "#!/usr/bin/env bash\nset -euo pipefail",
                checkout_source_stage(
                    workdir=self.workdir,
                    base_commit=self.task.base_commit,
                ),
                setup_script,
                prepared_snapshot_stage(workdir=self.workdir),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class OpenFPGALoaderTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return OpenFPGALoaderImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return OpenFPGALoaderImageDefault(self.get_profile(profile_name), task)


template = OpenFPGALoaderTemplate()
