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


REPO = "MikePopoloski/slang"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-gcc9": Profile(
        name="legacy-gcc9",
        image_name="hwe-slang-legacy-gcc9:v1",
        base_image="ubuntu:20.04",
        workdir=WORKDIR,
    ),
    "modern-gcc12": Profile(
        name="modern-gcc12",
        image_name="hwe-slang-modern-gcc12:v1",
        base_image="ubuntu:22.04",
        workdir=WORKDIR,
    ),
}


def _base_os_packages(profile_name: str) -> str:
    compiler_packages = {
        "legacy-gcc9": "gcc-9 g++-9",
        "modern-gcc12": "gcc-12 g++-12",
    }[profile_name]
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        f"make {compiler_packages} cmake ninja-build ccache pkg-config "
        "python3 python3-dev python3-venv python3-pip "
        "libboost-dev zlib1g-dev procps less"
    )


def _runtime_env(profile_name: str) -> str:
    compiler = {"legacy-gcc9": "9", "modern-gcc12": "12"}[profile_name]
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            CC=gcc-{compiler} \\
            CXX=g++-{compiler} \\
            CCACHE_DIR=/root/.cache/ccache \\
            CCACHE_MAXSIZE=20G \\
            CMAKE_BUILD_PARALLEL_LEVEL=8 \\
            CTEST_PARALLEL_LEVEL=8
        """
    ).strip()


def _compiler_links(profile_name: str) -> str:
    compiler = {"legacy-gcc9": "9", "modern-gcc12": "12"}[profile_name]
    return dedent(
        f"""
        RUN ln -sf /usr/bin/gcc-{compiler} /usr/local/bin/gcc && \\
            ln -sf /usr/bin/g++-{compiler} /usr/local/bin/g++ && \\
            ln -sf /usr/bin/gcc-{compiler} /usr/local/bin/cc && \\
            ln -sf /usr/bin/g++-{compiler} /usr/local/bin/c++
        """
    ).strip()


def _modern_cmake_install(profile_name: str) -> str:
    if profile_name != "modern-gcc12":
        return ""
    return dedent(
        """
        RUN python3 -m pip install --no-cache-dir cmake==3.31.10
        """
    ).strip()


def _toolchain_probe(profile_name: str) -> str:
    compiler = {"legacy-gcc9": "9", "modern-gcc12": "12"}[profile_name]
    return dedent(
        f"""
        RUN git --version && \\
            gcc-{compiler} --version && \\
            g++-{compiler} --version && \\
            cmake --version && \\
            ninja --version && \\
            ccache --version && \\
            python3 --version
        """
    ).strip()


def _clone_repository() -> str:
    return dedent(
        f"""
        RUN mkdir -p /workspace && \\
            git clone https://github.com/{REPO}.git {WORKDIR} && \\
            cd {WORKDIR} && \\
            git cat-file -e f45a71546111084ca26910fdacac9e05c667d66a^{{commit}} && \\
            git cat-file -e ef5f5573e6adf509e4f4aeaf42b80e0bcc773064^{{commit}}
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[slang] prepare representative baseline {base_commit}"
        if [[ -f build/linux/Makefile && ! -f CMakeLists.txt ]]; then
          rm -rf build/linux/obj bin/linux
          # The 2017 build shipped pre-standard optional / variant shims in the
          # Makefile include path. Remove them when compiling with GCC 9 so the
          # standard C++17 headers are selected instead.
          rm -f build/linux/optional build/linux/variant
          make -C build/linux -j8 CXX="$CXX"
          test -x bin/linux/unittests
        else
          rm -rf build /opt/slang-fetchcontent
          cmake -S . -B build -G Ninja \\
            -DCMAKE_BUILD_TYPE=Release \\
            -DCMAKE_C_COMPILER="$CC" \\
            -DCMAKE_CXX_COMPILER="$CXX" \\
            -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \\
            -DFETCHCONTENT_BASE_DIR=/opt/slang-fetchcontent \\
            -DSLANG_INCLUDE_TESTS=ON \\
            -DSLANG_INCLUDE_TOOLS=ON \\
            -DSLANG_INCLUDE_PYLIB=OFF \\
            -DSLANG_USE_MIMALLOC=OFF
          cmake --build build --target unittests -- -j8
          test -x build/bin/unittests
        fi
        """
    ).strip()


def _checkout_source_stage(base_commit: str) -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        git reset --hard
        git clean -ffdx
        git checkout --force {base_commit}

        if [[ -f .gitmodules ]]; then
          echo "[slang] initialize submodules required by {base_commit}"
          git submodule sync --recursive
          git submodule update --init --recursive --depth 1
          find . -mindepth 2 -name .git -type f -delete
        fi

        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -m "source baseline snapshot"
        # Historical and current gitversion.cmake variants both understand a
        # two-component release tag; using three components is misread as a
        # prerelease suffix by the newest variant.
        git tag v0.0
        """
    ).strip()


class SlangImageBase(ImageBase):

    def dockerfile(self) -> str:
        sections = [
            f"FROM {self.base_image}",
            "ENV DEBIAN_FRONTEND=noninteractive",
            _runtime_env(self.profile.name),
            (
                "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                f"    apt-get install -y --no-install-recommends {_base_os_packages(self.profile.name)} && \\\n"
                "    rm -rf /var/lib/apt/lists/*"
            ),
            _compiler_links(self.profile.name),
            _modern_cmake_install(self.profile.name),
            _toolchain_probe(self.profile.name),
            _clone_repository(),
            f"WORKDIR {self.workdir}",
            'CMD ["/bin/bash"]',
        ]
        return "\n\n".join(section for section in sections if section)


class SlangImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        cache_id = f"hwe-slang-{self.profile.name}-ccache"
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id={cache_id},target=/root/.cache/ccache bash /home/prepare.sh && rm -f /home/prepare.sh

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
                + _checkout_source_stage(self.task.base_commit),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class SlangTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return SlangImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return SlangImageDefault(self.get_profile(profile_name), task)


template = SlangTemplate()
