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
    prepared_orphan_snapshot_stage,
)


REPO = "clash-lang/clash-compiler"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
ORPHAN_BASE_COMMITS = (
    "4b474c4f055301f73f2a545941a343162c349b34",
)
PROFILES = {
    "stack-cabal-multighc": Profile(
        name="stack-cabal-multighc",
        image_name="hwe-clash-compiler-stack-cabal:v1",
        base_image="ubuntu:22.04",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        """
        ENV DEBIAN_FRONTEND=noninteractive \
            LANG=C.UTF-8 \
            LC_ALL=C.UTF-8 \
            GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            STACK_ROOT=/opt/stack \
            CABAL_DIR=/opt/cabal \
            PATH=/root/.ghcup/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin
        """
    ).strip()


def _os_install() -> str:
    packages = (
        "alex autoconf automake bash bison build-essential ca-certificates "
        "cmake coreutils curl diffutils file findutils flex g++ gcc ghdl git "
        "git-lfs gperf happy iverilog jq libffi-dev libgmp-dev libgmp10 "
        "libncurses-dev libnuma-dev libreadline-dev libtinfo-dev libtinfo5 "
        "libtool make patch perl pkg-config procps python3 tar tcl-dev unzip "
        "verilator wget xz-utils yosys z3 zip zlib1g-dev zstd"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \
            apt-get install -y --no-install-recommends {packages} && \
            apt-get clean && \
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _haskell_toolchains() -> str:
    return dedent(
        """
        ARG GHCUP_VERSION=0.1.50.2
        ARG GHC_VERSION=8.2.2
        ARG CABAL_VERSION=3.10.3.0
        ARG STACK_VERSION=3.11.1
        ARG STACK_SHA256=67c66e918801c41ae4d286b1c91f9124f691c1c7d56071b53889cf4a5c667550
        RUN curl -fsSL \
              "https://downloads.haskell.org/~ghcup/${GHCUP_VERSION}/x86_64-linux-ghcup-${GHCUP_VERSION}" \
              -o /usr/local/bin/ghcup && \
            chmod +x /usr/local/bin/ghcup && \
            ghcup install ghc "${GHC_VERSION}" --set && \
            ghcup install cabal "${CABAL_VERSION}" --set && \
            curl -fsSL \
              "https://github.com/commercialhaskell/stack/releases/download/v${STACK_VERSION}/stack-${STACK_VERSION}-linux-x86_64-bin" \
              -o "/tmp/stack-${STACK_VERSION}-linux-x86_64-bin" && \
            echo "${STACK_SHA256}  /tmp/stack-${STACK_VERSION}-linux-x86_64-bin" | sha256sum -c - && \
            install -m 0755 "/tmp/stack-${STACK_VERSION}-linux-x86_64-bin" /usr/local/bin/stack && \
            rm -f "/tmp/stack-${STACK_VERSION}-linux-x86_64-bin" && \
            mkdir -p "${STACK_ROOT}" "${CABAL_DIR}"
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            ghcup --version && \
            ghc --version && \
            cabal --version && \
            stack --version && \
            gcc --version && \
            ghdl --version && \
            iverilog -V && \
            verilator --version && \
            yosys -V && \
            z3 --version
        """
    ).strip()


def _checkout_stage(base_commit: str) -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        git checkout --force {base_commit}
        git clean -ffdx
        if [[ -f .gitmodules ]]; then
          echo "[clash] initializing historical submodules"
          git submodule sync --recursive
          git -c protocol.file.allow=always submodule update --init --recursive
        fi
        git config user.email setup@local.invalid
        git config user.name env-builder
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[clash] default preparation for {base_commit}"
        if [[ -f stack.yaml ]]; then
          echo "[clash] Stack resolver epoch"
          stack --no-terminal setup
          stack --no-terminal build --only-dependencies --jobs 8
        elif [[ -f cabal.project ]]; then
          echo "[clash] Cabal-only GHC 8.2 epoch"
          # Early freezes recorded GHC 8.2.1 exactly; CI built these trees with
          # GHC 8.2.2 after discarding the generated freeze.
          rm -f cabal.project.freeze
          if grep -q '^repository head\.hackage$' cabal.project; then
            sed -i '/^repository head\.hackage$/,/^$/ s/^/-- /' cabal.project
          fi
          sed -E -i \
            's/^([[:space:]]*flags:[[:space:]]+)([A-Za-z0-9_-]+)$/\1+\2/' \
            cabal.project
          sed -i 's/^[[:space:]]*documentation: True$/  documentation: False/' cabal.project
          cabal v2-update
          cabal v2-build --only-dependencies all --jobs=8
        else
          echo "unsupported Clash build layout at {base_commit}" >&2
          exit 1
        fi
        """
    ).strip()


class ClashCompilerImageBase(ImageBase):

    def dockerfile(self) -> str:
        orphan_fetches = " && ".join(
            f"git fetch --no-tags origin {commit}" for commit in ORPHAN_BASE_COMMITS
        )
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                _runtime_env(),
                _os_install(),
                _haskell_toolchains(),
                _toolchain_probe(),
                dedent(
                    f"""
                    RUN mkdir -p /workspace && \
                        git clone https://github.com/{REPO}.git {self.workdir} && \
                        cd {self.workdir} && \
                        {orphan_fetches}
                    """
                ).strip(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class ClashCompilerImageDefault(ImageDefault):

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
                + _checkout_stage(self.task.base_commit),
                setup_script.rstrip(),
                prepared_orphan_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class ClashCompilerTemplate(RepoTemplate):
    repo = REPO
    language = "haskell"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return ClashCompilerImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return ClashCompilerImageDefault(self.get_profile(profile_name), task)


template = ClashCompilerTemplate()
