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


REPO = "ghdl/ghdl"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "gnat7-legacy-mcode": Profile(
        name="gnat7-legacy-mcode",
        image_name="hwe-ghdl-gnat7-legacy-mcode:v1",
        base_image="ubuntu:18.04",
        workdir=WORKDIR,
    ),
    "gnat8-legacy-synth": Profile(
        name="gnat8-legacy-synth",
        image_name="hwe-ghdl-gnat8-legacy-synth:v1",
        base_image="ubuntu:18.04",
        workdir=WORKDIR,
    ),
    "gnat12-mcode": Profile(
        name="gnat12-mcode",
        image_name="hwe-ghdl-gnat12-mcode:v1",
        base_image="debian:bookworm-slim",
        workdir=WORKDIR,
    ),
}


def _compiler_version(profile_name: str) -> str:
    return {
        "gnat7-legacy-mcode": "7",
        "gnat8-legacy-synth": "8",
        "gnat12-mcode": "12",
    }[profile_name]


def _base_os_packages(profile_name: str) -> str:
    compiler = _compiler_version(profile_name)
    packages = (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        f"make gcc-{compiler} g++-{compiler} gnat-{compiler} "
        f"libgnat-{compiler} zlib1g-dev libzstd-dev "
        "python3 pkg-config gawk procps less"
    )
    if profile_name == "gnat12-mcode":
        packages += " python3-dev python3-venv python3-pip python3-pytest"
    return packages


def _runtime_env(profile_name: str) -> str:
    compiler = _compiler_version(profile_name)
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CC=gcc-{compiler} \
            CXX=g++-{compiler} \
            GNATMAKE=gnatmake-{compiler} \
            PATH=/opt/ghdl/bin:$PATH
        """
    ).strip()


def _toolchain_probe(profile_name: str) -> str:
    compiler = _compiler_version(profile_name)
    return dedent(
        f"""
        RUN git --version && \
            gcc-{compiler} --version && \
            g++-{compiler} --version && \
            gnatmake-{compiler} --version && \
            python3 --version && \
            make --version
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    compiler = _compiler_version(profile_name)
    return dedent(
        f"""
        echo "[GHDL] prepare {base_commit}"
        configure_args=(
          --prefix=/opt/ghdl
          CC=gcc-{compiler}
          CXX=g++-{compiler}
          GNATMAKE=gnatmake-{compiler}
        )
        if grep -q -- '--enable-synth)' configure; then
          configure_args+=(--enable-synth)
        fi
        if ./configure --help | grep -q -- '--disable-werror'; then
          configure_args+=(--disable-werror)
        fi
        ./configure "${{configure_args[@]}}"
        if grep -q -- '-gnatwae' Makefile; then
          make -j8 GNATFLAGS='-gnaty3befhkmr -gnatwa -aO. -gnatf -gnat05 -g -gnata'
        else
          make -j8
        fi
        make install
        /opt/ghdl/bin/ghdl --version
        test -x ./ghdl_mcode
        """
    ).strip()


class GhdlImageBase(ImageBase):

    def dockerfile(self) -> str:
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
                (
                    f"RUN ln -sf /usr/bin/gcc-{_compiler_version(self.profile.name)} /usr/local/bin/gcc && \\\n"
                    f"    ln -sf /usr/bin/g++-{_compiler_version(self.profile.name)} /usr/local/bin/g++ && \\\n"
                    f"    ln -sf /usr/bin/gnatmake-{_compiler_version(self.profile.name)} /usr/local/bin/gnatmake"
                ),
                _toolchain_probe(self.profile.name),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} fetch --no-tags origin \\\n"
                    "      refs/pull/1796/head:refs/remotes/origin/pull/1796/head"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class GhdlImageDefault(ImageDefault):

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


class GhdlTemplate(RepoTemplate):
    repo = REPO
    language = "vhdl"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return GhdlImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return GhdlImageDefault(self.get_profile(profile_name), task)


template = GhdlTemplate()
