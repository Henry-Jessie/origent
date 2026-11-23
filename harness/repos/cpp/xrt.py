from __future__ import annotations

from pathlib import Path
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


REPO = "Xilinx/XRT"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
HISTORY_PROBES = (
    "aca581bbd4e9132187398bd1ac3580f8c1868d7b",
    "69cbafe340360582b5b9b587992fafddcabe7702",
    "6f8cf3018cfde5013e22ca59423a660d21d93ee8",
    "a75b5c6f47d8d9d9dd85ea1248f0d93b6b8778b2",
)
PROFILES = {
    "ubuntu22-gcc11-cmake": Profile(
        name="ubuntu22-gcc11-cmake",
        image_name="hwe-xrt-ubuntu22-gcc11-cmake:v13",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "bash ca-certificates git git-lfs curl wget jq patch diffutils file findutils "
        "xz-utils unzip zip tar gzip bzip2 rsync cpio less procps strace pciutils kmod "
        "build-essential gcc g++ clang lld make cmake ninja-build ccache pkg-config "
        "autoconf automake libtool flex bison bc dkms linux-libc-dev linux-headers-generic "
        "python3 python3-dev python3-venv python3-pip python3-setuptools python3-wheel "
        "pybind11-dev "
        "libboost-all-dev libdrm-dev opencl-headers ocl-icd-libopencl1 "
        "ocl-icd-opencl-dev libcurl4-openssl-dev libssl-dev libncurses-dev "
        "libudev-dev libsystemd-dev uuid-dev libyaml-dev libjson-glib-dev "
        "libxml2-dev systemtap-sdt-dev "
        "rapidjson-dev protobuf-compiler libprotobuf-dev libprotoc-dev "
        "libelf-dev libdw-dev libffi-dev libarchive-dev zlib1g-dev "
        "libgtest-dev googletest libjpeg-dev libpng-dev libtiff-dev "
        "libopencv-core-dev lsb-release"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CC=gcc \
            CXX=g++ \
            CMAKE_GENERATOR=Ninja \
            CCACHE_DIR=/root/.cache/ccache \
            CCACHE_MAXSIZE=40G \
            XILINX_XRT=/workspace/xrt
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            git lfs version && \
            gcc --version && \
            hwe-xrt-gcc --version && \
            g++ --version && \
            clang --version && \
            cmake --version && \
            ninja --version && \
            ccache --version && \
            python3 --version && \
            pkg-config --modversion libdrm OpenCL
        """
    ).strip()


def _gcc_compat_wrapper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail

        # XRT releases around 2020-2021 infer the glibc version from the
        # basename returned by this GCC query.  Ubuntu 22.04 returns the
        # unversioned libc.so.6, while those releases require libc-X.Y.so.
        if [[ $# -eq 1 && "$1" == "-print-file-name=libc.so.6" ]]; then
          shopt -s nullglob
          compat_libcs=(/opt/xrt-compat/libc-*.so)
          if [[ ${#compat_libcs[@]} -eq 1 ]]; then
            printf '%s\n' "${compat_libcs[0]}"
            exit 0
          fi
        fi

        exec /usr/bin/gcc "$@"
        """
    ).strip()


def _gxx_compat_wrapper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail
        args=()
        for arg in "$@"; do
          case "$arg" in
            */libboost_filesystem.a|*/libboost_system.a|*/libboost_program_options.a)
              arg="${arg%.a}.so"
              ;;
          esac
          args+=("$arg")
        done
        exec /usr/bin/g++ -include limits -include stdexcept \
          -Wno-error=nonnull -Wno-error=deprecated-declarations "${args[@]}"
        """
    ).strip()


def _clone_repository() -> str:
    probes = " ".join(HISTORY_PROBES)
    return dedent(
        f"""
        RUN mkdir -p /workspace /opt/repoenv && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            cd {WORKDIR} && \
            for sha in {probes}; do \
              git cat-file -e "$sha^{{commit}}"; \
              git update-ref "refs/hwe/history/$sha" "$sha"; \
            done && \
            echo 'repo={REPO}' > /opt/repoenv/profile.txt && \
            echo 'profile=ubuntu22-gcc11-cmake' >> /opt/repoenv/profile.txt && \
            echo 'workdir={WORKDIR}' >> /opt/repoenv/profile.txt
        """
    ).strip()


def _default_prepare_helper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail

        cd /workspace/xrt

        # XRT acquired gitlink dependencies during its modern C++17 era.  Old
        # commits have no .gitmodules file, so do not initialize globally.
        if [[ -f .gitmodules ]]; then
          git submodule sync --recursive
          git submodule update --init --recursive
        fi

        rm -rf build/hwe-default
        cmake -S src -B build/hwe-default -G Ninja \
          -DCMAKE_BUILD_TYPE=Release \
          -DCMAKE_C_COMPILER=/usr/local/bin/hwe-xrt-gcc \
          -DCMAKE_CXX_COMPILER=g++ \
          -DXRT_NATIVE_BUILD=yes \
          -DXRT_STATIC_BUILD=OFF \
          -DXRT_ENABLE_DKMS=OFF \
          -DXRT_ENABLE_HIP=OFF \
          -DXRT_UPSTREAM=ON

        cmake --build build/hwe-default --target help > /tmp/hwe-xrt-targets.txt
        if grep -Eq '(^|[[:space:]])xclbinutil([:[:space:]]|$)' /tmp/hwe-xrt-targets.txt; then
          cmake --build build/hwe-default --target xclbinutil -- -j8
          xclbinutil_path=$(find build/hwe-default -type f -name xclbinutil -perm -111 -print -quit)
          test -n "$xclbinutil_path"
          "$xclbinutil_path" --help >/dev/null
        elif grep -Eq '(^|[[:space:]])xclbincat([:[:space:]]|$)' /tmp/hwe-xrt-targets.txt; then
          cmake --build build/hwe-default --target xclbincat -- -j8
          xclbincat_path=$(find build/hwe-default -type f -name xclbincat -perm -111 -print -quit)
          test -n "$xclbincat_path"
          "$xclbincat_path" --help >/dev/null
        fi
        ctest --test-dir build/hwe-default -N
        ccache --show-stats
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[XRT] configure a native software baseline at {base_commit}"
        /usr/local/bin/hwe-xrt-default-prepare
        test -f build/hwe-default/CMakeCache.txt
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        git clean -ffd
        """
    ).strip()


def _prepared_snapshot_script() -> str:
    return dedent(
        f"""
        # Preserve initialized submodule contents in the image but keep them
        # outside the synthetic root snapshot.  Candidate patches belong to
        # XRT itself rather than to the nested repositories.
        mapfile -t hwe_submodule_paths < <(
          if [[ -f .gitmodules ]]; then
            git config --file .gitmodules --get-regexp path 2>/dev/null |
              awk '{{print $2}}'
          fi
        )
        for submodule_path in "${{hwe_submodule_paths[@]}}"; do
          if [[ -e "$submodule_path/.git" ]]; then
            rm -rf "$submodule_path/.git"
          fi
        done

        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        printf '/build*/\n' > .git/info/exclude
        for submodule_path in "${{hwe_submodule_paths[@]}}"; do
          printf '/%s/\n' "$submodule_path" >> .git/info/exclude
        done
        git add -A -- .
        git commit -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class XrtImageBase(ImageBase):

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
                "COPY hwe-xrt-gcc /usr/local/bin/hwe-xrt-gcc",
                "COPY g++ /usr/local/bin/g++",
                (
                    "RUN chmod 0755 /usr/local/bin/hwe-xrt-gcc /usr/local/bin/g++ && \\\n"
                    "    mkdir -p /opt/xrt-compat && \\\n"
                    "    glibc_version=$(getconf GNU_LIBC_VERSION | awk '{print $2}') && \\\n"
                    "    touch \"/opt/xrt-compat/libc-${glibc_version}.so\""
                ),
                (
                    "ENV CC=/usr/local/bin/hwe-xrt-gcc \\\n"
                    "    CXXFLAGS=\"-include limits -include stdexcept -Wno-error=nonnull -Wno-error=deprecated-declarations -Wno-error=range-loop-construct -Wno-error=deprecated-copy\""
                ),
                "COPY boost-detail-endian.hpp /usr/local/include/boost/detail/endian.hpp",
                (
                    "RUN mkdir -p /tmp/hwe-rocm-clr \\\n"
                    "      /opt/hwe-hip-rocm-6.1.2/include/hip/amd_detail && \\\n"
                    "    curl -fsSL --retry 5 \\\n"
                    "      https://github.com/ROCm/clr/archive/refs/tags/rocm-6.1.2.tar.gz \\\n"
                    "      | tar -xz --strip-components=1 -C /tmp/hwe-rocm-clr && \\\n"
                    "    cp -a /tmp/hwe-rocm-clr/hipamd/include/hip/amd_detail/. \\\n"
                    "      /opt/hwe-hip-rocm-6.1.2/include/hip/amd_detail/ && \\\n"
                    "    rm -rf /tmp/hwe-rocm-clr"
                ),
                "COPY ocl_icd.h /usr/local/include/ocl_icd.h",
                _toolchain_probe(),
                _clone_repository(),
                "COPY hwe-xrt-default-prepare /usr/local/bin/hwe-xrt-default-prepare",
                "RUN chmod 0755 /usr/local/bin/hwe-xrt-default-prepare",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [
            FileSpec(
                "hwe-xrt-gcc",
                _gcc_compat_wrapper() + "\n",
            ),
            FileSpec(
                "g++",
                _gxx_compat_wrapper() + "\n",
            ),
            FileSpec(
                "hwe-xrt-default-prepare",
                _default_prepare_helper() + "\n",
            ),
            FileSpec(
                "boost-detail-endian.hpp",
                dedent(
                    """
                    #pragma once
                    #include <boost/predef/other/endian.h>

                    #ifndef BOOST_BYTE_ORDER
                    #if BOOST_ENDIAN_LITTLE_BYTE
                    #define BOOST_BYTE_ORDER 1234
                    #elif BOOST_ENDIAN_BIG_BYTE
                    #define BOOST_BYTE_ORDER 4321
                    #elif BOOST_ENDIAN_LITTLE_WORD
                    #define BOOST_BYTE_ORDER 3412
                    #endif
                    #endif
                    """
                ).lstrip(),
            ),
            FileSpec(
                "ocl_icd.h",
                Path(__file__).with_name("xrt_ocl_icd_2_2_11.h").read_text(),
            ),
        ]


class XrtImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-xrt-ccache,target=/root/.cache/ccache \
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


class XrtTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return XrtImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return XrtImageDefault(self.get_profile(profile_name), task)


template = XrtTemplate()
