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


REPO = "verilog-to-routing/vtr-verilog-to-routing"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-gcc9-cmake": Profile(
        name="legacy-gcc9-cmake",
        image_name="hwe-vtr-legacy-gcc9-cmake:v1",
        base_image="ubuntu:20.04",
        workdir=WORKDIR,
    ),
    "modern-gcc12-cmake": Profile(
        name="modern-gcc12-cmake",
        image_name="hwe-vtr-modern-gcc12-cmake:v1",
        base_image="ubuntu:22.04",
        workdir=WORKDIR,
    ),
}


def _compiler_version(profile: Profile) -> str:
    return "9" if profile.name == "legacy-gcc9-cmake" else "12"


def _base_os_packages(profile: Profile) -> str:
    compiler = _compiler_version(profile)
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils time "
        f"make cmake ninja-build gcc-{compiler} g++-{compiler} clang bison flex "
        "gawk pkg-config swig tcl-dev libreadline-dev libffi-dev libfl-dev "
        "zlib1g-dev libxml2-dev libxml2-utils libgtk-3-dev libx11-dev "
        "libtbb-dev libeigen3-dev libcapnp-dev capnproto "
        "libboost-system-dev libboost-python-dev libboost-filesystem-dev "
        "python3 python3-dev python3-venv python3-pip "
        "default-jre graphviz iverilog verilator procps less"
    )


def _runtime_env(profile: Profile) -> str:
    compiler = _compiler_version(profile)
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            CC=gcc-{compiler} \\
            CXX=g++-{compiler} \\
            VTR_ROOT={WORKDIR}
        """
    ).strip()


def _toolchain_probe(profile: Profile) -> str:
    compiler = _compiler_version(profile)
    return dedent(
        f"""
        RUN git --version && \\
            gcc-{compiler} --version && \\
            g++-{compiler} --version && \\
            cmake --version && \\
            make --version && \\
            ninja --version && \\
            bison --version && \\
            flex --version && \\
            python3 --version && \\
            iverilog -V && \\
            verilator --version
        """
    ).strip()


def _profile_setup_script(profile: Profile, base_commit: str) -> str:
    if profile.name == "legacy-gcc9-cmake":
        cmake_params = "-DVTR_IPO_BUILD=off -DVPR_USE_EZGL=off"
        build_body = dedent(
            """
            # A few July 2017 bases predate the upstream Tatum setup/hold type
            # correction, but their selected changes and usable test route are
            # in Odin. Avoid configuring an unrelated, known-broken VPR target.
            if grep -q \
              'std::shared_ptr<tatum::SetupTimingAnalyzer> setup_hold_analyzer_' \
              vpr/SRC/timing/concrete_timing_info.h 2>/dev/null; then
              make -j8 CMAKE_PARAMS="$cmake_params" odin_II
              test -x ODIN_II/odin_II
            else
              make -j8 CMAKE_PARAMS="$cmake_params" vpr
              test -x build/vpr/vpr
            fi
            """
        ).strip()
    else:
        cmake_params = (
            "-DVTR_IPO_BUILD=off -DVPR_USE_EZGL=off "
            "-DWITH_PARMYS=off -DWITH_ODIN=off"
        )
        build_body = dedent(
            """
            make -j8 CMAKE_PARAMS="$cmake_params" vpr
            test -x build/vpr/vpr
            """
        ).strip()
    return dedent(
        f"""
        echo "[VTR] preparing {profile.name} baseline {base_commit}"
        test -f Makefile
        test -f CMakeLists.txt
        rm -rf build
        cmake_params={cmake_params!r}
        {build_body}
        """
    ).strip()


def _checkout_source_script(profile: Profile, base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        git clean -ffdqx
        if [[ -f .gitmodules ]]; then
          echo "[VTR] initializing submodules required by {profile.name} at {base_commit}"
          git submodule sync --recursive
          git submodule update --init --recursive --jobs 8
        fi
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
        git commit -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class VtrImageBase(ImageBase):

    def dockerfile(self) -> str:
        compiler = _compiler_version(self.profile)
        continuation = " \\" + "\n"
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(self.profile),
                (
                    f"RUN apt-get -o Acquire::Check-Date=false update &&{continuation}"
                    "    apt-get install -y --no-install-recommends "
                    f"{_base_os_packages(self.profile)} &&{continuation}"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    f"RUN ln -sf /usr/bin/gcc-{compiler} /usr/local/bin/gcc &&{continuation}"
                    f"    ln -sf /usr/bin/g++-{compiler} /usr/local/bin/g++ &&{continuation}"
                    f"    ln -sf /usr/bin/gcc-{compiler} /usr/local/bin/cc &&{continuation}"
                    f"    ln -sf /usr/bin/g++-{compiler} /usr/local/bin/c++"
                ),
                _toolchain_probe(self.profile),
                (
                    f"RUN mkdir -p /workspace /opt/repoenv &&{continuation}"
                    f"    git clone --no-checkout https://github.com/{REPO}.git {self.workdir} &&{continuation}"
                    f"    printf '%s\\n' {self.profile.name} > /opt/repoenv/repo_profile"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class VtrImageDefault(ImageDefault):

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
            self.profile,
            self.task.base_commit,
        )
        body = "\n\n".join(
            [
                _checkout_source_script(self.profile, self.task.base_commit),
                setup_script.rstrip(),
                _prepared_snapshot_script(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class VtrTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return VtrImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return VtrImageDefault(self.get_profile(profile_name), task)


template = VtrTemplate()
