from __future__ import annotations

import re
import subprocess
from textwrap import dedent
from pathlib import Path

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


REPO = "The-OpenROAD-Project/OpenROAD"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
REPRESENTATIVE_BASE_COMMITS = (
    "21b1537cc3a3f4e2cd483aa5ec70d1d666558c6c",
    "f98d0af9f85e8cf820a5a656c1c58bee69e04d93",
    "fba1ec974ddb0b51d219d8060aa323d7e5d14d36",
    "811dc2ff51b9d20bb83f2c9bd4c3f203d9864bba",
    "6700b008b56983aad47331ba170c6a6e31a59bd0",
    "eef7448f9bf7e404562c0a703380e7694eeaeecb",
    "2510fa5857df3ee33d5b90c50df5555d3c53eeea",
)

# These upstream development images contain the matching OpenROAD dependency
# families (Boost, SWIG, Eigen, Lemon, spdlog, Qt, Tcl, and OR-Tools).  Pinning
# the manifests keeps a profile stable even when Docker Hub's latest tag moves.
PROFILES = {
    "legacy-ubuntu20-cmake39": Profile(
        name="legacy-ubuntu20-cmake39",
        image_name="hwe-openroad-legacy-ubuntu20-cmake39:v4",
        base_image=(
            "openroad/ubuntu20.04-dev@"
            "sha256:d68f42668f5911765a0013102082981384a864c6ab7a76777fada550fbfd192f"
        ),
        workdir=WORKDIR,
    ),
    "legacy-ubuntu20-boost186-cmake39": Profile(
        name="legacy-ubuntu20-boost186-cmake39",
        image_name="hwe-openroad-legacy-ubuntu20-boost186-cmake39:v1",
        base_image=(
            "openroad/ubuntu20.04-dev@"
            "sha256:d68f42668f5911765a0013102082981384a864c6ab7a76777fada550fbfd192f"
        ),
        workdir=WORKDIR,
    ),
    "modern-ubuntu22-cxx17": Profile(
        name="modern-ubuntu22-cxx17",
        image_name="hwe-openroad-modern-ubuntu22-cxx17:v4",
        base_image=(
            "openroad/ubuntu22.04-dev@"
            "sha256:c1b68f1addd14cc6a2c02942415c19ff01fda7c55dbdab4f226f3f3b631ffa75"
        ),
        workdir=WORKDIR,
    ),
    "current-ubuntu24-cxx20": Profile(
        name="current-ubuntu24-cxx20",
        image_name="hwe-openroad-current-ubuntu24-cxx20:v2",
        base_image=(
            "openroad/ubuntu24.04-dev@"
            "sha256:c3c57d09c80e4eda69a7e43ce5c9243ea9f2b022f4ee24bc937e8db9fd41de3e"
        ),
        workdir=WORKDIR,
    ),
}

MODERN_SPDLOG_1_15_BOUNDARY = "e566af64717f255e36e8336bc04c16ccc8c0dc76"


def _base_os_packages(profile_name: str) -> str:
    packages = (
        "git ca-certificates bash curl wget jq patch diffutils file findutils "
        "make cmake ninja-build ccache python3 python3-pip tcl rsync procps less "
        "bison flex libfl-dev libyaml-cpp-dev"
    )
    if profile_name in {
        "legacy-ubuntu20-cmake39",
        "legacy-ubuntu20-boost186-cmake39",
    }:
        packages += " libspdlog-dev libfmt-dev"
    if profile_name == "legacy-ubuntu20-cmake39":
        packages += " libboost-dev libboost-test-dev libboost-serialization-dev"
    if profile_name == "current-ubuntu24-cxx20":
        packages += (
            " libboost-dev libboost-filesystem-dev libboost-program-options-dev"
            " libboost-iostreams-dev"
            " libboost-serialization-dev libboost-system-dev libboost-thread-dev"
            " liblzma-dev libzstd-dev"
        )
    return packages


def _runtime_env() -> str:
    return dedent(
        """
        ENV DEBIAN_FRONTEND=noninteractive \
            TZ=Etc/UTC \
            LANG=C.UTF-8 \
            LC_ALL=C.UTF-8 \
            GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CMAKE_BUILD_PARALLEL_LEVEL=8 \
            MAKEFLAGS=-j8 \
            CCACHE_DIR=/root/.cache/ccache \
            CCACHE_MAXSIZE=60G
        """
    ).strip()


def _tcl_runtime_env() -> str:
    return dedent(
        """
        ENV C_INCLUDE_PATH=/usr/include/tcl \
            CPLUS_INCLUDE_PATH=/usr/include/tcl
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
            ccache --version && \
            swig -version && \
            echo 'puts [info patchlevel]' | tclsh && \
            python3 --version
        """
    ).strip()


def _legacy_swig_install() -> str:
    return dedent(
        """
        RUN install_dir=$(mktemp -d) && \
            cd "$install_dir" && \
            wget -O swig-4.0.1.tar.gz \
              https://github.com/swig/swig/archive/rel-4.0.1.tar.gz && \
            echo 'ef6a6d1dec755d867e7f5e860dc961f7  swig-4.0.1.tar.gz' | md5sum -c - && \
            tar xzf swig-4.0.1.tar.gz && \
            cd swig-rel-4.0.1 && \
            ./autogen.sh && \
            ./configure --prefix=/usr/local && \
            make -j8 && \
            make install && \
            rm -rf "$install_dir" && \
            swig -version
        """
    ).strip()


def _legacy_spdlog_compat() -> str:
    return dedent(
        """
        RUN rm -rf /usr/local/include/spdlog \
                   /usr/local/lib/cmake/spdlog \
                   /usr/local/lib/pkgconfig/spdlog.pc && \
            sed -i 's#  *-D spdlog_ROOT=/usr/local##g' \
              /etc/openroad_deps_prefixes.txt && \
            test -f /usr/include/spdlog/spdlog.h && \
            test -f /usr/include/fmt/core.h
        """
    ).strip()


def _legacy_boost_compat() -> str:
    return dedent(
        """
        RUN rm -rf /usr/local/include/boost \
                   /usr/local/lib/cmake/Boost-* \
                   /usr/local/lib/cmake/boost_* \
                   /usr/local/lib/libboost* && \
            sed -i -E 's#[[:space:]]+-D[[:space:]]+Boost_ROOT=/usr/local##g' \
              /etc/openroad_deps_prefixes.txt && \
            echo ' -D Boost_ROOT=/usr' >> /etc/openroad_deps_prefixes.txt && \
            ldconfig && \
            test ! -e /usr/local/include/boost/version.hpp && \
            grep -q '#define BOOST_VERSION 107100' /usr/include/boost/version.hpp && \
            test -e /usr/lib/x86_64-linux-gnu/libboost_serialization.so
        """
    ).strip()


def _modern_spdlog_install(version: str) -> str:
    minor_version = version.split(".")[1]
    patch_version = version.split(".")[2]
    return dedent(
        f"""
        RUN install_dir=$(mktemp -d) && \
            rm -rf /usr/local/include/spdlog \
                   /usr/local/include/fmt \
                   /usr/local/lib/cmake/spdlog \
                   /usr/local/lib/cmake/fmt \
                   /usr/local/lib/pkgconfig/spdlog.pc \
                   /usr/local/lib/libspdlog* \
                   /usr/local/lib/libfmt* && \
            git clone --depth 1 --branch v{version} \
              https://github.com/gabime/spdlog.git "$install_dir/spdlog" && \
            cmake -S "$install_dir/spdlog" -B "$install_dir/spdlog/build" -G Ninja \
              -DCMAKE_BUILD_TYPE=Release \
              -DCMAKE_INSTALL_PREFIX=/usr/local \
              -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
              -DSPDLOG_BUILD_EXAMPLE=OFF \
              -DSPDLOG_BUILD_TESTS=OFF && \
            cmake --build "$install_dir/spdlog/build" --target install -- -j8 && \
            rm -rf "$install_dir" && \
            test ! -e /usr/local/include/fmt && \
            test ! -e /usr/local/lib/libfmt* && \
            grep -q '#define SPDLOG_VER_MAJOR 1' /usr/local/include/spdlog/version.h && \
            grep -q '#define SPDLOG_VER_MINOR {minor_version}' \
              /usr/local/include/spdlog/version.h && \
            grep -q '#define SPDLOG_VER_PATCH {patch_version}' \
              /usr/local/include/spdlog/version.h
        """
    ).strip()


def _modern_spdlog_epoch_boundary(base_commit: str) -> bool:
    commit = subprocess.run(
        ["git", "show", f"{base_commit}:etc/DependencyInstaller.sh"],
        cwd=Path(__file__).parents[3] / "repo" / "The-OpenROAD-Project__OpenROAD",
        capture_output=True,
        text=True,
        check=True,
    )
    lowercase_match = re.search(
        r"^\s*spdlogVersion=([0-9.]+)",
        commit.stdout,
        re.MULTILINE,
    )
    uppercase_match = re.search(
        r'^\s*SPDLOG_VERSION="([0-9.]+)"',
        commit.stdout,
        re.MULTILINE,
    )
    version = lowercase_match.group(1) if lowercase_match else None
    if version is None and uppercase_match is not None:
        version = uppercase_match.group(1)
    return version not in (None, "1.8.1")


def _is_ancestor(base_commit: str, boundary: str) -> bool:
    repo_path = (
        Path(__file__).parents[3] / "repo" / "The-OpenROAD-Project__OpenROAD"
    )
    if not repo_path.is_dir():
        if base_commit == REPRESENTATIVE_BASE_COMMITS[-1]:
            return True
        raise FileNotFoundError(
            f"Local OpenROAD clone required at {repo_path} to resolve spdlog epoch for {base_commit}"
        )
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", boundary, base_commit],
        cwd=repo_path,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def _current_boost_compat() -> str:
    return dedent(
        """
        RUN rm -rf /usr/local/include/boost \
                   /usr/local/lib/cmake/Boost-* \
                   /usr/local/lib/cmake/boost_* \
                   /usr/local/lib/libboost* && \
            sed -i -E 's#[[:space:]]+-D[[:space:]]+Boost_ROOT=/usr/local##g' \
              /etc/openroad_deps_prefixes.txt && \
            echo ' -D Boost_ROOT=/usr' >> /etc/openroad_deps_prefixes.txt && \
            ldconfig && \
            test -f /usr/include/boost/version.hpp && \
            test -e /usr/lib/x86_64-linux-gnu/libboost_system.so && \
            test -e /usr/lib/x86_64-linux-gnu/libboost_serialization.so
        """
    ).strip()


def _clone_repository() -> str:
    commits = " ".join(REPRESENTATIVE_BASE_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            cd {WORKDIR} && \
            for sha in {commits}; do \
              git cat-file -e "$sha^{{commit}}" || git fetch --no-tags origin "$sha"; \
              git update-ref "refs/hwe/base/$sha" "$sha"; \
            done
        """
    ).strip()


def _prepare_helper() -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        test -f CMakeLists.txt

        echo "[OpenROAD] initialize exact top-level historical gitlinks"
        git submodule sync --recursive
        git submodule update --init --jobs 8

        if [[ -f src/PDNSim/.gitmodules ]] && \
           grep -q 'The-OpenROAD-Project/superlu.git' src/PDNSim/.gitmodules; then
          echo "[OpenROAD] redirect retired PDNSim SuperLU fork"
          git -C src/PDNSim config submodule.modules/superlu.url \
            https://github.com/xiaoyeli/superlu.git
        fi
        git submodule update --init --recursive --jobs 8

        swig_fixed=0
        while IFS= read -r -d '' path; do
          if grep -qF 'find_package(SWIG REQUIRED 3.0)' "$path"; then
            sed -i \
              's/find_package(SWIG REQUIRED 3.0)/find_package(SWIG 3.0 REQUIRED)/' \
              "$path"
            swig_fixed=$((swig_fixed + 1))
          fi
        done < <(find . -type f -name CMakeLists.txt -print0)
        if [[ $swig_fixed -gt 0 ]]; then
          echo "[OpenROAD] normalized FindSWIG order in $swig_fixed CMake files"
        fi

        if [[ -f /usr/local/lib/libcudd.a ]] && \
           grep -q '^  OpenSTA$' src/CMakeLists.txt && \
           ! grep -q 'libcudd\\.a' src/CMakeLists.txt; then
          echo "[OpenROAD] propagate historical OpenSTA CUDD dependency"
          sed -i '/^  OpenSTA$/a\\  /usr/local/lib/libcudd.a' src/CMakeLists.txt
        fi

        echo "[OpenROAD] configure a clean release build"
        rm -rf build
        cmake_args=(
          -DCMAKE_BUILD_TYPE=Release
          -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
          -DCMAKE_C_COMPILER_LAUNCHER=ccache
          -DCMAKE_CXX_COMPILER_LAUNCHER=ccache
        )
        if [[ -f /usr/include/tcl/tcl.h ]]; then
          export C_INCLUDE_PATH="/usr/include/tcl${{C_INCLUDE_PATH:+:$C_INCLUDE_PATH}}"
          export CPLUS_INCLUDE_PATH="/usr/include/tcl${{CPLUS_INCLUDE_PATH:+:$CPLUS_INCLUDE_PATH}}"
          cmake_args+=(
            -DTCL_INCLUDE_PATH=/usr/include/tcl
            -DTCL_LIBRARY=/usr/lib/x86_64-linux-gnu/libtcl.so
          )
        fi
        if [[ -f /usr/include/FlexLexer.h ]]; then
          cmake_args+=(-DFLEX_INCLUDE_DIR=/usr/include)
        fi
        if grep -q 'BUILD_GUI' CMakeLists.txt; then
          cmake_args+=(-DBUILD_GUI=OFF)
        fi

        deps_args=()
        if [[ -s /etc/openroad_deps_prefixes.txt ]]; then
          deps_text=$(tr '\\n' ' ' < /etc/openroad_deps_prefixes.txt)
          read -r -a deps_args <<< "$deps_text"
        fi

        cmake -G Ninja -B build . "${{cmake_args[@]}}" "${{deps_args[@]}}"
        if [[ $# -eq 0 ]]; then
          set -- openroad
        fi
        cmake --build build --target "$@" -- -j8

        openroad_bin=""
        for candidate in build/src/openroad build/openroad; do
          if [[ -x "$candidate" ]]; then
            openroad_bin="$candidate"
            break
          fi
        done
        if [[ -z "$openroad_bin" ]]; then
          openroad_bin=$(find build -type f -name openroad -perm -111 -print -quit)
        fi
        if [[ -z "$openroad_bin" || ! -x "$openroad_bin" ]]; then
          echo "[OpenROAD] built openroad executable was not found" >&2
          exit 21
        fi

        mkdir -p /opt/repoenv
        realpath "$openroad_bin" > /opt/repoenv/openroad_bin.txt
        "$openroad_bin" -no_splash -exit </dev/null
        ccache --show-stats
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[OpenROAD] prepare default baseline {base_commit}"
        /usr/local/bin/hwe-openroad-prepare
        test -x "$(cat /opt/repoenv/openroad_bin.txt)"
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        """
    ).strip()


def _prepared_snapshot_script() -> str:
    return prepared_orphan_snapshot_stage(
        workdir=WORKDIR,
        base_commit_path=BASE_COMMIT_PATH,
    )


class OpenRoadImageBase(ImageBase):
    base_commit: str

    def __init__(self, profile: Profile, base_commit: str | None = None):
        super().__init__(profile)
        self.base_commit = (
            base_commit
            if base_commit is not None
            else REPRESENTATIVE_BASE_COMMITS[-1]
        )

    def dockerfile(self) -> str:
        stages = [
            f"FROM {self.base_image}",
            "USER root",
            _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false \\\n"
                    "      -o Acquire::Retries=5 \\\n"
                    "      -o Acquire::http::Timeout=30 \\\n"
                    "      -o Acquire::https::Timeout=30 \\\n"
                    "      -o Acquire::ForceIPv4=true update && \\\n"
                    "    apt-get -o Acquire::Retries=5 \\\n"
                    "      -o Acquire::http::Timeout=30 \\\n"
                    "      -o Acquire::https::Timeout=30 \\\n"
                    "      -o Acquire::ForceIPv4=true \\\n"
                    f"      install -y --no-install-recommends {_base_os_packages(self.profile.name)} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
            ]
        if self.profile.name in {
            "legacy-ubuntu20-cmake39",
            "legacy-ubuntu20-boost186-cmake39",
        }:
            stages.append(_legacy_spdlog_compat())
            if self.profile.name == "legacy-ubuntu20-cmake39":
                stages.append(_legacy_boost_compat())
            stages.append(_legacy_swig_install())
        elif self.profile.name == "modern-ubuntu22-cxx17":
            stages.append(
                _modern_spdlog_install(
                    version="1.15.0"
                    if _is_ancestor(
                        self.base_commit,
                        MODERN_SPDLOG_1_15_BOUNDARY,
                    )
                    else "1.8.1"
                )
            )
        elif self.profile.name == "current-ubuntu24-cxx20":
            stages.append(_current_boost_compat())
        stages.extend(
            [
                _toolchain_probe(),
                _clone_repository(),
                _tcl_runtime_env(),
                "COPY hwe-openroad-prepare /usr/local/bin/hwe-openroad-prepare",
                "RUN chmod 0755 /usr/local/bin/hwe-openroad-prepare",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )
        return "\n\n".join(stages)

    def files(self) -> list[FileSpec]:
        return [FileSpec("hwe-openroad-prepare", _prepare_helper() + "\n")]


class OpenRoadImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        cache_id = self.profile.name.replace("_", "-")
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-openroad-ccache-{cache_id},target=/root/.cache/ccache \
                  --mount=type=cache,id=hwe-openroad-ccache-persist-{cache_id},target=/opt/repoenv/ccache \
                  bash /home/prepare.sh && rm -f /home/prepare.sh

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


class OpenRoadTemplate(RepoTemplate):
    repo = REPO
    language = "verilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return OpenRoadImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return OpenRoadImageDefault(self.get_profile(profile_name), task)


template = OpenRoadTemplate()
