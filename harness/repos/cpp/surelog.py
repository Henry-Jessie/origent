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


REPO = "chipsalliance/Surelog"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "gcc11-cmake-history": Profile(
        name="gcc11-cmake-history",
        image_name="hwe-surelog-gcc11-cmake-history:v2",
        base_image="ubuntu:22.04",
        workdir=WORKDIR,
    ),
}


def _base_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip zip "
        "tar gzip bzip2 file findutils make gcc-11 g++-11 cmake ninja-build "
        "ccache pkg-config tcl swig uuid-dev libgoogle-perftools-dev zlib1g-dev "
        "python3 python3-dev python3-pip default-jre-headless lcov procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CC=gcc-11 \
            CXX=g++-11 \
            CCACHE_DIR=/root/.cache/ccache \
            CCACHE_MAXSIZE=40G
        """
    ).strip()


def _prepare_helper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail

        cd /workspace/surelog
        git submodule sync --recursive
        git submodule update --init --recursive --jobs 8

        export CFLAGS="${CFLAGS:-} -Wno-error=maybe-uninitialized"
        export CXXFLAGS="${CXXFLAGS:-} -Wno-error=maybe-uninitialized"

        antlr_runtime=third_party/antlr4/runtime/Cpp/runtime/CMakeLists.txt
        if [[ -f "$antlr_runtime" ]] && grep -q 'GIT_TAG.*v3.1.1' "$antlr_runtime"; then
          sed -i \\
            's/-Dgtest_force_shared_crt=ON/-Dgtest_force_shared_crt=ON -DCMAKE_CXX_FLAGS=-Wno-error=maybe-uninitialized/' \\
            "$antlr_runtime"
        fi

        python3 -m pip install --disable-pip-version-check orderedmultidict psutil

        rm -rf build dbuild
        cmake -S . -B build -G Ninja \\
          -DCMAKE_BUILD_TYPE=Release \\
          -DCMAKE_C_COMPILER=gcc-11 \\
          -DCMAKE_CXX_COMPILER=g++-11 \\
          -DCMAKE_C_COMPILER_LAUNCHER=ccache \\
          -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \\
          -DSURELOG_WITH_TCMALLOC=Off \\
          -DSURELOG_BUILD_TESTS=On

        /usr/local/bin/hwe-surelog-rebuild
        test -x build/bin/surelog
        build/bin/surelog --version
        ccache --show-stats
        """
    ).strip()


def _rebuild_helper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail

        cd /workspace/surelog
        if [[ -f /opt/repoenv/surelog-submodules.tsv && -f /tmp/gold.patch ]]; then
          git config --global --add url.https://github.com/.insteadOf git@github.com:
          git config --global --add url.https://github.com/.insteadOf ssh://git@github.com/
          git config --global --add url.https://github.com/.insteadOf git://github.com/
          while IFS=$'\t' read -r target_sha path; do
            prepared_sha=$(awk -F '\t' -v path="$path" '$2 == path {print $1}' \
              /opt/repoenv/surelog-submodules.tsv)
            [[ -n "$prepared_sha" ]] || continue
            [[ "$target_sha" != "$prepared_sha" ]] || continue

            key=$(git config -f .gitmodules --get-regexp '^submodule\\..*\\.path$' | \
              awk -v path="$path" '$2 == path {print $1; exit}')
            name=${key#submodule.}
            name=${name%.path}
            url=$(git config -f .gitmodules --get "submodule.$name.url")
            case "$url" in
              git@github.com:*) repo=${url#git@github.com:} ;;
              ssh://git@github.com/*) repo=${url#ssh://git@github.com/} ;;
              git://github.com/*) repo=${url#git://github.com/} ;;
              https://github.com/*) repo=${url#https://github.com/} ;;
              ../*) repo="chipsalliance/${url#../}" ;;
              *) echo "unsupported submodule URL for $path: $url" >&2; exit 22 ;;
            esac
            repo=${repo%.git}
            checkout=$(mktemp -d)
            git -C "$checkout" init --quiet
            git -C "$checkout" remote add origin "https://github.com/$repo.git"
            git -C "$checkout" fetch --no-tags --depth=1 origin "$target_sha"
            git -C "$checkout" checkout --quiet --detach FETCH_HEAD
            git -C "$checkout" submodule sync --recursive
            git -C "$checkout" submodule update --init --recursive --depth 1 --jobs 8
            find "$checkout" -name .git -type f -delete
            rm -rf "$checkout/.git"
            rm -rf "$path"
            mv "$checkout" "$path"
            find "$path" -type f -exec touch {} +
          done < <(
            awk '
              /^diff --git a\\// {
                path=$4
                sub(/^b\\//, "", path)
              }
              /^\\+Subproject commit / {
                print $3 "\t" path
              }
            ' /tmp/gold.patch
          )
        fi

        cmake --build build --target surelog-bin -- -j8
        if [[ ! -x build/bin/surelog && -x build/dist/Release/surelog ]]; then
          mkdir -p build/bin
          ln -sfn ../dist/Release/surelog build/bin/surelog
        fi
        test -x build/bin/surelog
        """
    ).strip()

def _profile_prepare(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[Surelog] prepare selected baseline {base_commit}"
        /usr/local/bin/hwe-surelog-prepare
        """
    ).strip()


def _snapshot_script(base_commit: str, prepare_script: str) -> str:
    setup = prepare_script.strip() or _profile_prepare(base_commit)
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}

        {setup}

        git ls-files -s | awk '$1 == "160000" {{print $2 "\\t" $4}}' \\
          > /tmp/hwe-surelog-submodules.tsv
        while IFS=$'\\t' read -r sha path; do
          [[ -n "$path" ]] || continue
          find "$path" -name .git -type f -delete
        done < /tmp/hwe-surelog-submodules.tsv

        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        printf '/build/\\n/dbuild/\\n' > .git/info/exclude

        add_args=(.)
        while IFS=$'\\t' read -r sha path; do
          [[ -n "$path" ]] || continue
          add_args+=(":(exclude)$path")
        done < /tmp/hwe-surelog-submodules.tsv
        git add -A -- "${{add_args[@]}}"
        while IFS=$'\\t' read -r sha path; do
          [[ -n "$path" ]] || continue
          git update-index --add --cacheinfo "160000,$sha,$path"
        done < /tmp/hwe-surelog-submodules.tsv
        git commit -m "prepared baseline snapshot"

        mkdir -p /opt/repoenv
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[Surelog] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class SurelogImageBase(ImageBase):
    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    "RUN ln -sf /usr/bin/gcc-11 /usr/local/bin/gcc && \\\n"
                    "    ln -sf /usr/bin/g++-11 /usr/local/bin/g++ && \\\n"
                    "    git config --system url.https://github.com/.insteadOf git://github.com/ && \\\n"
                    "    git --version && gcc --version && g++ --version && \\\n"
                    "    cmake --version && ninja --version && java -version && \\\n"
                    "    swig -version && python3 --version"
                ),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                "COPY hwe-surelog-prepare /usr/local/bin/hwe-surelog-prepare",
                "COPY hwe-surelog-rebuild /usr/local/bin/hwe-surelog-rebuild",
                (
                    "RUN chmod 0755 /usr/local/bin/hwe-surelog-prepare \\\n"
                    "    /usr/local/bin/hwe-surelog-rebuild"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [
            FileSpec("hwe-surelog-prepare", _prepare_helper() + "\n"),
            FileSpec("hwe-surelog-rebuild", _rebuild_helper() + "\n"),
        ]


class SurelogImageDefault(ImageDefault):
    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY hwe-surelog-prepare /usr/local/bin/hwe-surelog-prepare
            COPY hwe-surelog-rebuild /usr/local/bin/hwe-surelog-rebuild
            RUN chmod 0755 /usr/local/bin/hwe-surelog-prepare \\
                /usr/local/bin/hwe-surelog-rebuild
            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-surelog-ccache,target=/root/.cache/ccache \\
                bash /home/prepare.sh && rm -f /home/prepare.sh

            WORKDIR {self.workdir}
            CMD ["/bin/bash"]
            """
        ).strip()

    def files(self) -> list[FileSpec]:
        return [
            FileSpec("hwe-surelog-prepare", _prepare_helper() + "\n"),
            FileSpec("hwe-surelog-rebuild", _rebuild_helper() + "\n"),
            FileSpec(
                "prepare.sh",
                _snapshot_script(
                    self.task.base_commit,
                    self.task.prepare_script,
                )
                + "\n",
            )
        ]


class SurelogTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return SurelogImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return SurelogImageDefault(self.get_profile(profile_name), task)


template = SurelogTemplate()
