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


REPO = "apache/nuttx"
WORKDIR = lowercase_repo_workdir(REPO)
APPS_WORKDIR = "/workspace/apps"
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
KCONFIG_TOOLS_COMMIT = "9ad3e1ee75c7d39bfee8019ce44f4fd035d89584"
KCONFIG_TOOLS_SHA256 = (
    "7e0d477edf35b540c874e9312d0c3843440ee2d608bedeeaeda8ccdebf023d91"
)
PROFILES = {
    "host-sim-gcc11": Profile(
        name="host-sim-gcc11",
        image_name="hwe-nuttx-host-sim-gcc11:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc g++ clang cmake ninja-build ccache "
        "autoconf automake libtool libtool-bin pkg-config "
        "bison flex gperf gawk gettext texinfo "
        "libncurses-dev libelf-dev libssl-dev libffi-dev zlib1g-dev "
        "libusb-1.0-0-dev python3 python3-dev python3-venv python3-pip "
        "python3-setuptools python3-wheel genromfs "
        "gcc-arm-none-eabi gcc-riscv64-unknown-elf gdb-multiarch "
        "qemu-system-arm qemu-system-x86 qemu-system-misc "
        "strace valgrind expect socat netcat-openbsd procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            LC_ALL=C.UTF-8 \\
            LANG=C.UTF-8 \\
            NUTTX_APPS_DIR=/workspace/apps \\
            PATH=/opt/kconfig-frontends/bin:$PATH
        """
    ).strip()


def _kconfig_frontends_install() -> str:
    archive = f"tools-{KCONFIG_TOOLS_COMMIT}.tar.gz"
    url = (
        "https://github.com/patacongo/tools/archive/"
        f"{KCONFIG_TOOLS_COMMIT}.tar.gz"
    )
    return dedent(
        f"""
        RUN curl -fsSL --retry 5 {url} -o /tmp/{archive} && \\
            echo "{KCONFIG_TOOLS_SHA256}  /tmp/{archive}" | sha256sum -c - && \\
            mkdir -p /tmp/nuttx-tools && \\
            tar -xzf /tmp/{archive} -C /tmp/nuttx-tools --strip-components=1 && \\
            cd /tmp/nuttx-tools/kconfig-frontends && \\
            ./configure --prefix=/opt/kconfig-frontends \\
              --enable-mconf --disable-gconf --disable-qconf --enable-static && \\
            make -j8 && \\
            make install && \\
            rm -rf /tmp/{archive} /tmp/nuttx-tools
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc --version && \\
            g++ --version && \\
            clang --version && \\
            cmake --version && \\
            ninja --version && \\
            python3 --version && \\
            command -v kconfig-conf && \\
            arm-none-eabi-gcc --version && \\
            riscv64-unknown-elf-gcc --version && \\
            qemu-system-arm --version && \\
            qemu-system-riscv64 --version
        """
    ).strip()


def _python_tools_install() -> str:
    return dedent(
        """
        RUN python3 -m pip install --no-cache-dir \
              pyelftools==0.32 cxxfilt==0.3.0
        """
    ).strip()


def _supplemental_os_install() -> str:
    return dedent(
        """
        RUN apt-get -o Acquire::Check-Date=false update && \
            apt-get install -y --no-install-recommends xxd && \
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[NuttX] prepare host simulator at {base_commit}"
        test -f Makefile
        test -f Kconfig
        test -x tools/configure.sh
        test -d {APPS_WORKDIR}

        ./tools/configure.sh -l -a ../apps sim:nsh
        sed -i \
          's/^CONFIG_NSH_CONSOLE_LOGIN=y/# CONFIG_NSH_CONSOLE_LOGIN is not set/' \
          .config
        if [[ -f /opt/repoenv/legacy.version ]]; then
          cp /opt/repoenv/legacy.version .version
          chmod 755 .version
        fi
        make -j8
        test -x nuttx
        file nuttx
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}

        source_date="$(git show -s --format=%cI {base_commit})"
        apps_commit="$(git -C {APPS_WORKDIR} rev-list -1 \\
          --before="$source_date" refs/remotes/origin/master)"
        if [[ -z "$apps_commit" ]]; then
          echo "[NuttX] no compatible nuttx-apps commit before $source_date" >&2
          exit 20
        fi
        git -C {APPS_WORKDIR} checkout --force "$apps_commit"
        git -C {APPS_WORKDIR} clean -ffdx
        echo "[NuttX] apps baseline: $apps_commit ($source_date cutoff)"

        # The pre-2021 Makefiles require a checked-in-style .version file.
        # Generate it while the original tag database is still available,
        # because the evaluator snapshot deliberately replaces .git below.
        if [[ -f tools/Makefile.unix ]] && \
           grep -q '\$(TOPDIR)/\.version:' tools/Makefile.unix; then
          source_epoch="$(git show -s --format=%ct {base_commit})"
          version_tag="$(git for-each-ref --sort=-creatordate \
            --format='%(creatordate:unix) %(refname:strip=2)' refs/tags | \
            awk -v cutoff="$source_epoch" \
              '$1 <= cutoff && $2 !~ /-RC/ {{print $2; exit}}')"
          version="${{version_tag#nuttx-}}"
          if [[ "$version" =~ ^[0-9]+\.[0-9]+$ ]]; then
            version="${{version}}.0"
          fi
          if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
            echo "[NuttX] unable to derive legacy version at {base_commit}" >&2
            exit 21
          fi
          mkdir -p /opt/repoenv
          tools/version.sh -v "$version" -b "{base_commit[:12]}" \
            /opt/repoenv/legacy.version
          printf 'nuttx-%s\n' "$version" > /opt/repoenv/legacy_tag.txt
          echo "[NuttX] legacy version metadata: $version"
        fi

        rm -rf .git
        git init --quiet
        git config user.email setup@local.invalid
        git config user.name env-builder
        git config gc.auto 0
        git add -A -- .
        git commit --quiet -m "source baseline snapshot"
        if [[ -f /opt/repoenv/legacy_tag.txt ]]; then
          git tag "$(cat /opt/repoenv/legacy_tag.txt)"
        fi
        """
    ).strip()


class NuttXImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\"
                    "\n"
                    "    apt-get install -y --no-install-recommends "
                    f"{_base_os_packages()} && \\"
                    "\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                _kconfig_frontends_install(),
                _python_tools_install(),
                _supplemental_os_install(),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\"
                    "\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\"
                    "\n"
                    f"    git clone https://github.com/apache/nuttx-apps.git {APPS_WORKDIR}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class NuttXImageDefault(ImageDefault):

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
                _checkout_source_script(self.task.base_commit),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class NuttXTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return NuttXImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return NuttXImageDefault(self.get_profile(profile_name), task)


template = NuttXTemplate()
