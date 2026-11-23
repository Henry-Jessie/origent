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


REPO = "llvm/circt"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
EXTRA_BASE_COMMITS = (
    "50a169400a0c5eca26cd66e91515403e7862e51f",
    "8bdde2af88ec35c92d61e30e0333307a429d0933",
    "d4dafd7830d5cc175f562be63521488d70144ad6",
    "e9adb10bcf07730cf8663d0a0eaf59ca9b2d20ca",
)
PROFILES = {
    "gcc12-exact-llvm": Profile(
        name="gcc12-exact-llvm",
        image_name="hwe-circt-gcc12-exact-llvm:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc-12 g++-12 lld-14 ccache cmake ninja-build "
        "python3 python3-dev python3-venv python3-pip "
        "zlib1g-dev libzstd-dev libxml2-dev libedit-dev libncurses-dev "
        "libffi-dev pkg-config procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CC=gcc-12 \
            CXX=g++-12 \
            CCACHE_DIR=/root/.cache/ccache \
            CCACHE_MAXSIZE=80G
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            gcc-12 --version && \
            g++-12 --version && \
            ld.lld-14 --version && \
            ccache --version && \
            cmake --version && \
            ninja --version && \
            python3 --version
        """
    ).strip()


def _clone_repository() -> str:
    refs = " ".join(EXTRA_BASE_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            cd {WORKDIR} && \
            for sha in {refs}; do \
              git fetch --no-tags origin "$sha"; \
              git update-ref "refs/hwe/base/$sha" "$sha"; \
            done
        """
    ).strip()


def _llvm_repository() -> str:
    return dedent(
        """
        RUN git init --bare /opt/llvm-project.git && \
            git --git-dir=/opt/llvm-project.git remote add origin \
              https://github.com/llvm/llvm-project.git
        """
    ).strip()


def _prepare_helper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail

        cd /workspace/circt
        test -f CMakeLists.txt

        llvm_sha=$(git ls-tree HEAD llvm | awk '$2 == "commit" {print $3}')
        if [[ ! "$llvm_sha" =~ ^[0-9a-f]{40}$ ]]; then
          echo "[CIRCT] selected baseline has no LLVM gitlink" >&2
          exit 20
        fi

        rm -rf llvm build
        git --git-dir=/opt/llvm-project.git fetch \
          --no-tags --depth=1 origin "$llvm_sha"
        git --git-dir=/opt/llvm-project.git worktree prune
        git --git-dir=/opt/llvm-project.git worktree add \
          --force --detach "$PWD/llvm" "$llvm_sha"

        cmake -S llvm/llvm -B build -G Ninja \
          -DCMAKE_BUILD_TYPE=Release \
          -DCMAKE_C_COMPILER=gcc-12 \
          -DCMAKE_CXX_COMPILER=g++-12 \
          -DLLVM_USE_LINKER=lld \
          -DLLVM_CCACHE_BUILD=ON \
          -DLLVM_ENABLE_ASSERTIONS=ON \
          -DLLVM_ENABLE_PROJECTS=mlir \
          -DLLVM_EXTERNAL_PROJECTS=circt \
          -DLLVM_EXTERNAL_CIRCT_SOURCE_DIR="$PWD" \
          -DLLVM_TARGETS_TO_BUILD=host \
          -DLLVM_BUILD_EXAMPLES=OFF \
          -DLLVM_ENABLE_BINDINGS=OFF \
          -DLLVM_ENABLE_OCAMLDOC=OFF \
          -DLLVM_ENABLE_TERMINFO=OFF \
          -DLLVM_ENABLE_ZLIB=OFF \
          -DLLVM_ENABLE_ZSTD=OFF \
          -DLLVM_PARALLEL_LINK_JOBS=1 \
          -DMLIR_ENABLE_BINDINGS_PYTHON=OFF \
          -DCIRCT_BINDINGS_PYTHON_ENABLED=OFF \
          -DCIRCT_SLANG_FRONTEND_ENABLED=OFF \
          -DVERILATOR_DISABLE=ON

        if [[ $# -eq 0 ]]; then
          set -- circt-opt circt-translate FileCheck
        fi
        if [[ -f llvm/mlir/include/mlir/Dialect/GPU/IR/CompilationAttrInterfaces.td ]]; then
          mapfile -t mlir_gen_targets < <(
            ninja -C build -t targets all |
              awk -F: '$1 ~ /^MLIR.*Gen$/ {print $1}' |
              sort -u
          )
          cmake --build build --target "${mlir_gen_targets[@]}" -- -j8
        fi
        cmake --build build --target "$@" -- -j8
        ccache --show-stats
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[CIRCT] prepare exact LLVM baseline {base_commit}"
        /usr/local/bin/hwe-circt-prepare
        test -x build/bin/circt-opt
        test -x build/bin/circt-translate
        test -x build/bin/FileCheck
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
        rm -f llvm/.git
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        printf '/build/\\n/llvm/\\n' > .git/info/exclude
        git add -A
        git commit -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        """
    ).strip()


class CirctImageBase(ImageBase):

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
                "RUN ln -s /usr/bin/ld.lld-14 /usr/local/bin/ld.lld",
                _llvm_repository(),
                _clone_repository(),
                "COPY hwe-circt-prepare /usr/local/bin/hwe-circt-prepare",
                "RUN chmod 0755 /usr/local/bin/hwe-circt-prepare",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [FileSpec("hwe-circt-prepare", _prepare_helper() + "\n")]


class CirctImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-circt-llvm-objects,target=/opt/llvm-project.git/objects --mount=type=cache,id=hwe-circt-ccache,target=/root/.cache/ccache bash /home/prepare.sh && rm -f /home/prepare.sh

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


class CirctTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return CirctImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return CirctImageDefault(self.get_profile(profile_name), task)


template = CirctTemplate()
