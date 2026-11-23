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


REPO = "Xilinx/mlir-aie"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"

# PR 1540's base is no longer reachable from the repository's default refs, but
# it is present at the upstream object ID and is selected by the task input.
EXTRA_BASE_COMMITS = ("b5a60d05e3a44797fc019bdfb60147303f656da9",)

PROFILES = {
    "gcc12-exact-llvm": Profile(
        name="gcc12-exact-llvm",
        image_name="hwe-mlir-aie-gcc12-exact-llvm:v3",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc-12 g++-12 clang-14 lld-14 ccache ninja-build "
        "python3 python3-dev python3-venv python3-pip python3-setuptools "
        "python3-numpy python3-yaml python3-pygments pybind11-dev "
        "libboost-all-dev libelf-dev uuid-dev zlib1g-dev libzstd-dev "
        "libxml2-dev libedit-dev libncurses-dev libffi-dev pkg-config "
        "procps less"
    )


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            CC=gcc-12 \\
            CXX=g++-12 \\
            CCACHE_DIR=/root/.cache/ccache \\
            CCACHE_MAXSIZE=80G \\
            PATH={WORKDIR}/build/bin:{WORKDIR}/llvm-install/bin:/usr/local/bin:$PATH \\
            LD_LIBRARY_PATH={WORKDIR}/build/lib:{WORKDIR}/llvm-install/lib
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc-12 --version && \\
            g++-12 --version && \\
            clang-14 --version && \\
            ld.lld-14 --version && \\
            ccache --version && \\
            cmake --version && \\
            ninja --version && \\
            python3 --version && \\
            lit --version
        """
    ).strip()


def _clone_repository() -> str:
    refs = " ".join(EXTRA_BASE_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace && \\
            git clone https://github.com/{REPO}.git {WORKDIR} && \\
            cd {WORKDIR} && \\
            for sha in {refs}; do \\
              git fetch --no-tags origin "$sha"; \\
              git update-ref "refs/hwe/base/$sha" "$sha"; \\
            done
        """
    ).strip()


def _llvm_repository() -> str:
    return dedent(
        """
        RUN git init --bare /opt/llvm-project.git && \\
            git --git-dir=/opt/llvm-project.git remote add origin \\
              https://github.com/llvm/llvm-project.git
        """
    ).strip()


def _prepare_helper() -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        test -f CMakeLists.txt
        test -f utils/clone-llvm.sh

        llvm_sha=$(sed -n -E \\
          -e 's/^(export[[:space:]]+)?commithash=([0-9a-f]{{40}}).*$/\\2/p' \\
          -e 's/^LLVM_PROJECT_COMMIT=([0-9a-f]{{40}}).*$/\\1/p' \\
          utils/clone-llvm.sh | head -n1)
        if [[ ! "$llvm_sha" =~ ^[0-9a-f]{{40}}$ ]]; then
          echo "[MLIR-AIE] could not resolve the selected LLVM revision" >&2
          exit 20
        fi

        rm -rf build install llvm llvm-build llvm-install cmakeModules
        mkdir -p llvm-install
        llvm_root="$PWD/llvm-install"

        use_wheel=false
        if grep -q -- '--get-wheel-version' utils/clone-llvm.sh; then
          wheel_version=$(bash utils/clone-llvm.sh --get-wheel-version)
          if [[ -z "$wheel_version" ]]; then
            echo "[MLIR-AIE] empty MLIR wheel version" >&2
            exit 21
          fi
          wheel_dir=/root/.cache/pip/hwe-mlir-aie-wheels/$wheel_version
          mkdir -p "$wheel_dir"
          python3 -m pip download --no-deps \\
            --dest "$wheel_dir" \\
            --find-links \\
              https://github.com/Xilinx/mlir-aie/releases/expanded_assets/mlir-distro \\
            "mlir==$wheel_version"
          wheel_path=$(find "$wheel_dir" -maxdepth 1 -type f -name 'mlir-*.whl' \\
            -print -quit)
          test -n "$wheel_path"
          unzip -q "$wheel_path" -d llvm-install
          test -d llvm-install/mlir
          llvm_root="$PWD/llvm-install/mlir"
          for directory in bin include lib share; do
            if [[ -e "$llvm_root/$directory" ]]; then
              ln -s "mlir/$directory" "llvm-install/$directory"
            fi
          done
          common_constraints="$llvm_root/include/mlir/IR/CommonTypeConstraints.td"
          if [[ ! -f "$common_constraints" ]] || \\
             ! grep -q 'class VectorOfNonZeroRankOf' "$common_constraints"; then
            git --git-dir=/opt/llvm-project.git fetch \\
              --no-tags --depth=1 origin "$llvm_sha"
            mkdir -p "$(dirname "$common_constraints")"
            git --git-dir=/opt/llvm-project.git show \\
              "$llvm_sha:mlir/include/mlir/IR/CommonTypeConstraints.td" \\
              > "$common_constraints.tmp"
            mv "$common_constraints.tmp" "$common_constraints"
          fi

          wheel_complete=true
          if grep -Rqs 'mlir/Dialect/Transform/IR/TransformInterfaces.td' \\
               include lib tools 2>/dev/null && \\
             [[ ! -f "$llvm_root/include/mlir/Dialect/Transform/IR/TransformInterfaces.td" ]]; then
            wheel_complete=false
          fi
          if grep -Rqs 'mlir/Support/MathExtras.h' \\
               include lib tools 2>/dev/null && \\
             [[ ! -f "$llvm_root/include/mlir/Support/MathExtras.h" ]]; then
            wheel_complete=false
          fi
          if grep -Rqs 'MLIRCopyOpInterface' \\
               CMakeLists.txt include lib tools 2>/dev/null && \\
             ! grep -Rqs 'MLIRCopyOpInterface' \\
               "$llvm_root/lib/cmake/mlir" 2>/dev/null; then
            wheel_complete=false
          fi
          if [[ "$wheel_complete" == true ]]; then
            use_wheel=true
            echo "[MLIR-AIE] exact MLIR wheel $wheel_version ($llvm_sha)"
          else
            echo "[MLIR-AIE] incomplete exact wheel; using source LLVM $llvm_sha"
            rm -rf llvm-install
            mkdir -p llvm-install
            llvm_root="$PWD/llvm-install"
          fi
        fi

        if [[ "$use_wheel" != true ]]; then
          git --git-dir=/opt/llvm-project.git fetch \\
            --no-tags --depth=1 origin "$llvm_sha"
          git --git-dir=/opt/llvm-project.git worktree prune
          git --git-dir=/opt/llvm-project.git worktree add \\
            --force --detach "$PWD/llvm" "$llvm_sha"

          cmake -S llvm/llvm -B llvm-build -G Ninja \\
            -DCMAKE_BUILD_TYPE=Release \\
            -DCMAKE_INSTALL_PREFIX="$PWD/llvm-install" \\
            -DCMAKE_C_COMPILER=gcc-12 \\
            -DCMAKE_CXX_COMPILER=g++-12 \\
            -DLLVM_USE_LINKER=lld \\
            -DLLVM_CCACHE_BUILD=ON \\
            -DLLVM_ENABLE_ASSERTIONS=ON \\
            -DLLVM_ENABLE_RTTI=ON \\
            -DLLVM_ENABLE_PROJECTS=mlir \\
            -DLLVM_TARGETS_TO_BUILD=host \\
            -DLLVM_BUILD_EXAMPLES=OFF \\
            -DLLVM_ENABLE_BINDINGS=OFF \\
            -DLLVM_ENABLE_OCAMLDOC=OFF \\
            -DLLVM_ENABLE_TERMINFO=OFF \\
            -DLLVM_INSTALL_UTILS=ON \\
            -DLLVM_PARALLEL_LINK_JOBS=1 \\
            -DMLIR_ENABLE_BINDINGS_PYTHON="${{HWE_MLIR_AIE_ENABLE_PYTHON:-OFF}}"
          cmake --build llvm-build --target install -- -j8
          echo "[MLIR-AIE] exact source LLVM $llvm_sha"
        fi

        aievec_conversion=lib/Dialect/AIEVec/Transforms/ConvertVectorToAIEVec.cpp
        if [[ -f "$aievec_conversion" ]] && grep -q 'compose({{0}})' "$aievec_conversion"; then
          sed -i 's/compose({{0}})/compose(ArrayRef<int64_t>{{0}})/g' \
            "$aievec_conversion"
        fi

        if [[ "${{HWE_MLIR_AIE_ENABLE_PYTHON:-OFF}}" != ON ]] && \
           grep -qx 'add_subdirectory(python)' CMakeLists.txt; then
          python3 -c 'from pathlib import Path; p=Path("CMakeLists.txt"); p.write_text(p.read_text().replace("add_subdirectory(python)", "if(HWE_ENABLE_REAL_PYTHON)\\n  add_subdirectory(python)\\nendif()", 1))'
        fi

        if [[ "$(git ls-tree HEAD -- cmake/modulesXilinx | awk '{{print $1}}')" == 160000 ]]; then
          git submodule update --init --depth 1 cmake/modulesXilinx
          cmake_module_dir="$PWD/cmake/modulesXilinx"
        else
          git clone --depth 1 https://github.com/Xilinx/cmakeModules.git \\
            cmakeModules
          cmake_module_dir="$PWD/cmakeModules"
        fi
        if [[ "$(git ls-tree HEAD -- third_party/bootgen | awk '{{print $1}}')" == 160000 ]]; then
          git submodule update --init --depth 1 third_party/bootgen
        fi
        if [[ "$(git ls-tree HEAD -- third_party/aie-rt | awk '{{print $1}}')" == 160000 ]]; then
          git submodule update --init --depth 1 third_party/aie-rt
        fi
        if [[ "$(git ls-tree HEAD -- runtime_lib/xaiengine/aie-rt | awk '{{print $1}}')" == 160000 ]]; then
          git submodule update --init --depth 1 runtime_lib/xaiengine/aie-rt
        fi
        if [[ "$(git ls-tree HEAD -- third_party/aie_api | awk '{{print $1}}')" == 160000 ]]; then
          git submodule update --init --depth 1 third_party/aie_api
        fi

        aievec_constraints=include/aie/Dialect/AIEVec/IR/AIEVecTypeConstraints.td
        if [[ -f "$aievec_constraints" ]] && \\
           grep -q 'VectorOfNonZeroRankOf' "$aievec_constraints" && \\
           ! grep -q 'CommonTypeConstraints.td' "$aievec_constraints"; then
          sed -i '/include "mlir\\/IR\\/BuiltinTypes.td"/a include "mlir/IR/CommonTypeConstraints.td"' \\
            "$aievec_constraints"
        fi

        for generator in utils/generate_events_json.py utils/generate_events_enum.py; do
          if [[ -f "$generator" ]]; then
            chmod 0755 "$generator"
          fi
        done

        enable_python=${{HWE_MLIR_AIE_ENABLE_PYTHON:-OFF}}
        if [[ -f utils/generate_events_enum.py ]] && \\
           grep -q -- '--output-dir' utils/generate_events_enum.py; then
          mkdir -p build/lib/regdb
          python3 utils/generate_events_enum.py \\
            -o build/lib/regdb --json events_database.json --python-prefix ""
        fi
        cat > .hwe-cmake-compat.cmake <<'EOF'
        if(NOT HWE_ENABLE_REAL_PYTHON AND NOT TARGET AIEPythonModules)
          add_custom_target(AIEPythonModules)
        endif()
        if(NOT HWE_ENABLE_REAL_PYTHON AND NOT TARGET GenerateTraceEventsEnum)
          add_custom_target(GenerateTraceEventsEnum)
        endif()
        EOF
        cmake -S . -B build -G Ninja \\
          -DCMAKE_BUILD_TYPE=Release \\
          -DCMAKE_C_COMPILER=gcc-12 \\
          -DCMAKE_CXX_COMPILER=g++-12 \\
          -DCMAKE_C_COMPILER_LAUNCHER=ccache \\
          -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \\
          -DCMAKE_MODULE_PATH="$cmake_module_dir" \\
          -DCMAKE_PROJECT_INCLUDE="$PWD/.hwe-cmake-compat.cmake" \\
          -DCMAKE_INSTALL_PREFIX="$PWD/install" \\
          -DLLVM_DIR="$llvm_root/lib/cmake/llvm" \\
          -DMLIR_DIR="$llvm_root/lib/cmake/mlir" \\
          -DLLVM_EXTERNAL_LIT="$(command -v lit)" \\
          -DLLVM_ENABLE_ASSERTIONS=ON \\
          -DLLVM_ENABLE_RTTI=ON \\
          -DLLVM_USE_LINKER=lld \\
          -DAIE_COMPILER=NONE \\
          -DAIE_LINKER=NONE \\
          -DHOST_COMPILER=NONE \\
          -DAIE_RUNTIME_TARGETS=x86_64 \\
          -DAIE_RUNTIME_TEST_TARGET=x86_64 \\
          -DHWE_ENABLE_REAL_PYTHON="$enable_python" \\
          -DAIE_ENABLE_BINDINGS_PYTHON="$enable_python" \\
          -DAIE_ENABLE_PYTHON_PASSES=OFF \\
          -DAIE_ENABLE_XRT_PYTHON_BINDINGS=OFF \\
          -DAIE_BUILD_CHESS_CLANG=OFF

        ninja -C build -t targets all > /tmp/hwe-mlir-aie-targets.txt
        if grep -q '^GenerateAIEEventsTD:' /tmp/hwe-mlir-aie-targets.txt; then
          cmake --build build --target GenerateAIEEventsTD -- -j1
        fi
        if grep -q '^MLIRAIEVecOpsIncGen:' /tmp/hwe-mlir-aie-targets.txt; then
          cmake --build build --target MLIRAIEVecOpsIncGen -- -j1
        fi
        rm -f /tmp/hwe-mlir-aie-targets.txt
        if [[ $# -eq 0 ]]; then
          set -- aie-opt aie-translate
        fi
        cmake --build build --target "$@" -- -j8
        test -x build/bin/aie-opt
        test -x "$llvm_root/bin/FileCheck"
        build/bin/aie-opt --version
        "$llvm_root/bin/FileCheck" --version
        ccache --show-stats
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[MLIR-AIE] prepare exact LLVM baseline {base_commit}"
        /usr/local/bin/hwe-mlir-aie-prepare
        test -x build/bin/aie-opt
        test -x build/bin/aie-translate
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
    return dedent(
        f"""
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        cat > .git/info/exclude <<'EOF'
        /build/
        /install/
        /llvm/
        /llvm-build/
        /llvm-install/
        /cmakeModules/
        /cmake/modulesXilinx/
        /third_party/bootgen/
        /third_party/aie-rt/
        /third_party/aie_api/
        /.hwe-cmake-compat.cmake
        EOF
        git add -A -- .
        git commit -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class MlirAieImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                'LABEL org.opencontainers.image.source="https://github.com/Xilinx/mlir-aie"',
                'LABEL io.hwe-bench.repository="Xilinx/mlir-aie"',
                'LABEL io.hwe-bench.profile="gcc12-exact-llvm"',
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    "    apt-get install -y --no-install-recommends libssl-dev && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    "RUN python3 -m pip install --no-cache-dir "
                    "'cmake==3.31.6' 'lit>=15,<24'"
                ),
                "RUN ln -sf /usr/bin/ld.lld-14 /usr/local/bin/ld.lld",
                (
                    "RUN git config --system --add url.https://github.com/.insteadOf git@github.com: && \\\n"
                    "    git config --system --add url.https://github.com/.insteadOf ssh://git@github.com/"
                ),
                _toolchain_probe(),
                _llvm_repository(),
                _clone_repository(),
                "COPY hwe-mlir-aie-prepare /usr/local/bin/hwe-mlir-aie-prepare",
                "RUN chmod 0755 /usr/local/bin/hwe-mlir-aie-prepare",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [FileSpec("hwe-mlir-aie-prepare", _prepare_helper() + "\n")]


class MlirAieImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-mlir-aie-llvm-objects,target=/opt/llvm-project.git/objects --mount=type=cache,id=hwe-mlir-aie-ccache,target=/root/.cache/ccache --mount=type=cache,id=hwe-mlir-aie-pip,target=/root/.cache/pip bash /home/prepare.sh && rm -f /home/prepare.sh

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


class MlirAieTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return MlirAieImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return MlirAieImageDefault(self.get_profile(profile_name), task)


template = MlirAieTemplate()
