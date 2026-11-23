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


REPO = "verilator/verilator"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
BISON_VERSION = "3.5.1"
BISON_ARCHIVE = f"bison-{BISON_VERSION}.tar.xz"
BISON_SHA256 = "3e7e097bd9709a2d5e40e69446b74b149733b3de864fadb7a9b54eca7b2a4dd0"
PROFILES = {
    "gcc12-autotools": Profile(
        name="gcc12-autotools",
        image_name="hwe-verilator-gcc12:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc-12 g++-12 autoconf automake libtool flex bison help2man "
        "perl python3 python3-dev python3-venv python3-pip ccache pkg-config "
        "libfl-dev zlib1g-dev liblz4-dev libsystemc-dev libz3-dev z3 "
        "cmake ninja-build numactl procps less"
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


def _bison_install() -> str:
    return dedent(
        f"""
        RUN wget -q https://ftp.gnu.org/gnu/bison/{BISON_ARCHIVE} \\
              -O /tmp/{BISON_ARCHIVE} && \\
            echo "{BISON_SHA256}  /tmp/{BISON_ARCHIVE}" | sha256sum -c - && \\
            tar -xJf /tmp/{BISON_ARCHIVE} -C /tmp && \\
            cd /tmp/bison-{BISON_VERSION} && \\
            ./configure --prefix=/opt/bison-{BISON_VERSION} --disable-nls CC=gcc-12 && \\
            make -j8 && \\
            make install && \\
            rm -rf /tmp/{BISON_ARCHIVE} /tmp/bison-{BISON_VERSION}
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc-12 --version && \\
            g++-12 --version && \\
            autoconf --version && \\
            flex --version && \\
            bison --version && \\
            perl --version && \\
            python3 --version && \\
            cmake --version && \\
            z3 --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[Verilator] prepare {base_commit}"
        unset VERILATOR_ROOT
        autoconf
        ./configure CC=gcc-12 CXX=g++-12
        make -C src -j8 opt
        ./bin/verilator --version
        test -x ./bin/verilator
        test -x ./bin/verilator_bin
        """
    ).strip()


class VerilatorImageBase(ImageBase):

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
                    "RUN ln -sf /usr/bin/gcc-12 /usr/local/bin/gcc && \\\n"
                    "    ln -sf /usr/bin/g++-12 /usr/local/bin/g++ && \\\n"
                    "    ln -sf /usr/bin/gcc-12 /usr/local/bin/cc && \\\n"
                    "    ln -sf /usr/bin/g++-12 /usr/local/bin/c++"
                ),
                _bison_install(),
                f"ENV PATH=/opt/bison-{BISON_VERSION}/bin:$PATH",
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

class VerilatorImageDefault(ImageDefault):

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


class VerilatorTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return VerilatorImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return VerilatorImageDefault(self.get_profile(profile_name), task)


template = VerilatorTemplate()
