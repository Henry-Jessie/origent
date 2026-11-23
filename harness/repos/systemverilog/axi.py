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


REPO = "pulp-platform/axi"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
BENDER_VERSION = "0.32.1"
BENDER_ASSET = "bender-x86_64-unknown-linux-gnu.tar.xz"
BENDER_SHA256 = "59a36723b056a06b266dc68d4ceedcd0aa17a1c096e8c2ea512af264ff6a13f6"
VERILATOR_VERSION = "5.032"
VERILATOR_ARCHIVE = f"verilator-{VERILATOR_VERSION}.tar.gz"
VERILATOR_SHA256 = "5a262564b10be8bdb31ff4fb67d77bcf5f52fc1b4e6c88d5ca3264fb481f1e41"

# One durable toolchain supports the complete selected history.  The manifests do
# span several dependency epochs, but current Bender can resolve each of them once
# the historically bare common_cells and common_verification declarations are
# treated as exact versions.  tech_cells_generic must remain a compatible range
# because common_cells requires a newer 0.2.x release than the direct manifest.
PROFILES = {
    "bender-v032-verilator5": Profile(
        name="bender-v032-verilator5",
        image_name="hwe-axi-bender-v032-verilator5:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make gcc g++ build-essential pkg-config autoconf automake libtool "
        "flex bison help2man perl python3 python3-dev python3-venv python3-pip "
        "iverilog yosys zlib1g-dev libfl-dev verilator ripgrep procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            BENDER_NONINTERACTIVE=1 \\
            CC=gcc \\
            CXX=g++ \\
            NUM_JOBS=8
        """
    ).strip()


def _bender_install() -> str:
    url = (
        "https://github.com/pulp-platform/bender/releases/download/"
        f"v{BENDER_VERSION}/{BENDER_ASSET}"
    )
    return dedent(
        f"""
        RUN curl -fsSL {url} -o /tmp/{BENDER_ASSET} && \\
            echo "{BENDER_SHA256}  /tmp/{BENDER_ASSET}" | sha256sum -c - && \\
            tar -xJf /tmp/{BENDER_ASSET} -C /tmp && \\
            install -m 0755 /tmp/bender-x86_64-unknown-linux-gnu/bender /usr/local/bin/bender && \\
            rm -rf /tmp/{BENDER_ASSET} /tmp/bender-x86_64-unknown-linux-gnu
        """
    ).strip()


def _verilator_install() -> str:
    url = (
        "https://github.com/verilator/verilator/archive/refs/tags/"
        f"v{VERILATOR_VERSION}.tar.gz"
    )
    return dedent(
        f"""
        RUN curl -L --fail --retry 4 --retry-all-errors {url} -o /tmp/{VERILATOR_ARCHIVE} && \\
            echo "{VERILATOR_SHA256}  /tmp/{VERILATOR_ARCHIVE}" | sha256sum -c - && \\
            tar -xzf /tmp/{VERILATOR_ARCHIVE} -C /tmp && \\
            cd /tmp/verilator-{VERILATOR_VERSION} && \\
            autoconf && ./configure --prefix=/opt/verilator-{VERILATOR_VERSION} && \\
            make -j8 && make install && \\
            rm -rf /tmp/{VERILATOR_ARCHIVE} /tmp/verilator-{VERILATOR_VERSION}
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc --version && \\
            g++ --version && \\
            make --version && \\
            python3 --version && \\
            bender --version && \\
            iverilog -V && \\
            /opt/verilator-5.032/bin/verilator --version && \\
            yosys -V
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[axi] default preparation for {base_commit}"
        test -f Bender.yml || test -f axi.core

        # These historical manifests used bare semver values when Bender's
        # resolver saw a much smaller tag universe.  Pin the two declared
        # primary dependency versions so a current resolver does not select
        # newer, mutually incompatible API epochs.  Do not exact-pin the direct
        # tech_cells_generic declaration: common_cells requires a compatible but
        # newer 0.2.x release.
        manifest_backup=""
        if [[ -f Bender.yml ]]; then
          manifest_backup="$(mktemp)"
          trap 'rm -f "$manifest_backup"' EXIT
          cp Bender.yml "$manifest_backup"
          sed -i -E \
            '/^[[:space:]]+common_verification:/ s/version: ([0-9]+\.[0-9]+\.[0-9]+)/version: "=\\1"/' \
            Bender.yml
          if rg -q 'cf_math_pkg::idx_width' src && \
             rg -q 'common_cells:.*version:[[:space:]]*"?1\.16\.' Bender.yml; then
            sed -i -E \
              '/^[[:space:]]+common_cells:/ s/version: [^ ,}}]+/version: "=1.19.0"/' \
              Bender.yml
          else
            sed -i -E \
              '/^[[:space:]]+common_cells:/ s/version: ([0-9]+\.[0-9]+\.[0-9]+)/version: "=\\1"/' \
              Bender.yml
          fi
        fi
        # With no historical Bender.lock, concurrent cold fetches can make
        # Bender 0.32.1 load a transitive manifest from the wrong compatible
        # tag before the exact root constraint is applied.  Resolve with one
        # Git operation at a time, then check out the resulting dependency
        # tree.
        bender --git-throttle 1 update
        bender sources > /tmp/axi-bender-sources.txt
        test -s /tmp/axi-bender-sources.txt
        if [[ -n "$manifest_backup" ]]; then
          cp "$manifest_backup" Bender.yml
        fi
        """
    ).strip()


class AxiImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                dedent(
                    f"""
                    RUN apt-get -o Acquire::Check-Date=false update && \\
                        apt-get install -y --no-install-recommends {_base_os_packages()} && \\
                        rm -rf /var/lib/apt/lists/*
                    """
                ).strip(),
                _bender_install(),
                _verilator_install(),
                "ENV PATH=/opt/verilator-5.032/bin:$PATH",
                _toolchain_probe(),
                # Three supplied bases are not reachable from the default branch;
                # fetch their public PR refs so their objects are available to
                # case-owned checkouts in fresh containers.
                dedent(
                    f"""
                    RUN mkdir -p /workspace && \\
                        git clone --no-single-branch https://github.com/{REPO}.git {WORKDIR} && \\
                        git -C {WORKDIR} fetch origin \\
                          refs/pull/113/head:refs/remotes/origin/hwe-pr/113/head \\
                          refs/pull/118/head:refs/remotes/origin/hwe-pr/118/head \\
                          refs/pull/124/head:refs/remotes/origin/hwe-pr/124/head
                    """
                ).strip(),
                f"WORKDIR {WORKDIR}",
                'CMD ["/bin/bash"]',
            ]
        )


class AxiImageDefault(ImageDefault):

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


class AxiTemplate(RepoTemplate):
    repo = REPO
    language = "systemverilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return AxiImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return AxiImageDefault(self.get_profile(profile_name), task)


template = AxiTemplate()
