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


REPO = "Limine-Bootloader/Limine"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
HISTORICAL_LIBGCC_COMMIT = "984485193484b28db984b8b679e93801472b05e0"
HISTORICAL_FREESTANDING_HEADERS_COMMIT = (
    "74f400838200f0b2968241155302cd1261e22b5f"
)
HISTORICAL_LIMINE_EFI_COMMIT = "d9e805feaa2a3e147fa227c7940feca33b5dc9d0"
HISTORICAL_TERMINAL_COMMIT = "9225cfb1415bee39a4bba4dd56a7421f56042dce"
HISTORICAL_FREESTANDING_TOOLCHAIN_COMMIT = (
    # The initial March 2023 helper emitted CROSS_* variables, while this
    # Limine epoch already consumed the renamed FREESTANDING_* interface.
    "17190a0dc2fa22d984de4cba6ce1da3299468a91"
)
HISTORICAL_BOOTSTRAP_LIBGCC_COMMIT = (
    # Published immediately before the PR 270 snapshot; it retains the
    # libgcc-i686.a archive required by that Makefile.
    "90938e7f61b6092a3712c329c82c7b08a1c0e1ad"
)

# PR 552 was based on a short-lived branch. GitHub still serves the commit by
# object ID, but a normal clone does not retain it through a named branch.
UNADVERTISED_CANDIDATE_COMMIT = "fdba6810d5a0fc916ef380598e1a24f897f445ba"

PROFILES = {
    "x86-llvm14-gcc11": Profile(
        name="x86-llvm14-gcc11",
        image_name="hwe-limine-x86-llvm14-gcc11:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "coreutils findutils grep sed gawk file xz-utils unzip zip tar gzip bzip2 "
        "make gcc g++ gcc-i686-linux-gnu binutils binutils-i686-linux-gnu "
        "clang llvm lld nasm "
        "autoconf automake libtool libtool-bin pkg-config m4 bison flex gettext texinfo "
        "uuid-dev python3 python3-pip python3-venv cmake ninja-build meson "
        "mtools xorriso genisoimage parted fdisk dosfstools e2fsprogs ntfs-3g "
        "qemu-system-x86 qemu-system-arm qemu-system-misc qemu-utils ovmf "
        "device-tree-compiler expect socat netcat-openbsd strace gdb-multiarch "
        "valgrind procps less xxd"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LC_ALL=C.UTF-8 \
            LANG=C.UTF-8 \
            HWE_LIMINE_PROFILE=x86-llvm14-gcc11
        """
    ).strip()


def _echfs_utils_install() -> str:
    commit = "ed17326634d879f63ba8619b93eb1e475ce9e4f2"
    return dedent(
        f"""
        RUN git clone https://github.com/echfs/echfs.git /tmp/echfs && \
            git -C /tmp/echfs checkout --detach {commit} && \
            cd /tmp/echfs/echfs-utils && \
            ./bootstrap && \
            ./configure --prefix=/usr/local && \
            make -j8 && \
            make install && \
            rm -rf /tmp/echfs
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            gcc --version && \
            i686-linux-gnu-gcc --version && \
            clang --version && \
            ld.lld --version && \
            llvm-objcopy --version && \
            nasm --version && \
            autoconf --version | head -1 && \
            automake --version | head -1 && \
            echfs-utils --help >/dev/null 2>&1 && \
            mkntfs --version >/dev/null 2>&1 && \
            qemu-system-x86_64 --version | head -1 && \
            qemu-system-aarch64 --version | head -1 && \
            qemu-system-riscv64 --version | head -1
        """
    ).strip()


def _legacy_toolchain_links() -> str:
    return dedent(
        """
        if [[ -d toolchain ]]; then
          mkdir -p toolchain/bin
          ln -sfn /usr/bin/i686-linux-gnu-gcc toolchain/bin/i386-elf-gcc
          ln -sfn /usr/bin/i686-linux-gnu-ld toolchain/bin/i386-elf-ld
          ln -sfn /usr/bin/i686-linux-gnu-ar toolchain/bin/i386-elf-ar
          ln -sfn /usr/bin/i686-linux-gnu-as toolchain/bin/i386-elf-as
          ln -sfn /usr/bin/i686-linux-gnu-objcopy toolchain/bin/i386-elf-objcopy
          ln -sfn /usr/bin/i686-linux-gnu-objdump toolchain/bin/i386-elf-objdump
          ln -sfn /usr/bin/i686-linux-gnu-readelf toolchain/bin/i386-elf-readelf
          ln -sfn /usr/bin/nasm toolchain/bin/nasm
          ln -sfn /usr/bin/gzip toolchain/bin/gzip
        fi
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[Limine] prepare default x86 build at {base_commit}"

        if [[ -x ./bootstrap ]]; then
          ./bootstrap
        elif [[ -x ./autogen.sh ]]; then
          NOCONFIGURE=1 ./autogen.sh
        fi

        if [[ -x ./configure ]]; then
          configure_args=(--disable-werror)
          if ./configure --help | grep -q -- '--enable-bios'; then
            configure_args+=(--enable-bios)
          fi
          ./configure "${{configure_args[@]}}"
        fi

        if [[ -f GNUmakefile ]] && grep -q '^\.PHONY: limine-bios' GNUmakefile; then
          make -j8 limine-bios
        else
          make -j8 all
        fi

        if [[ -d bin ]]; then
          find bin -maxdepth 1 -type f -print
          test -n "$(find bin -maxdepth 1 -type f -print -quit)"
        elif [[ -f limine.bin ]]; then
          file limine.bin
        elif [[ -f qloader2.bin ]] || [[ -f src/qloader2.bin ]]; then
          file qloader2.bin src/qloader2.bin 2>/dev/null || true
        else
          echo "[Limine] no expected build product found" >&2
          exit 22
        fi
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        if ! git cat-file -e {base_commit}^{{commit}} 2>/dev/null; then
          git fetch --no-tags origin {base_commit}
        fi
        git checkout --force {base_commit}
        git clean -ffdx

        # Dependency directories are nested Git repositories.  `git clean`
        # intentionally leaves those repositories behind when a prepared
        # layer is reused, so remove only bootstrap-owned directories before
        # reseeding the epoch-specific revisions below.
        rm -rf freestanding-toolchain freestanding-headers limine-efi \
          libgcc-binaries common/flanterm

        # Early 2023 snapshots download this helper through GitHub's retired
        # /raw URL shape.  Seed the revision that existed when those bootstrap
        # scripts were authored so they do not save a 404 HTML response as an
        # executable shell script.
        if [[ -f bootstrap ]] && \
           grep -q 'mintsuki/freestanding-toolchain/raw/trunk/freestanding-toolchain' \
             bootstrap; then
          curl --fail --location --silent --show-error \
            --output freestanding-toolchain \
            https://raw.githubusercontent.com/mintsuki/freestanding-toolchain/{HISTORICAL_FREESTANDING_TOOLCHAIN_COMMIT}/freestanding-toolchain
          chmod +x freestanding-toolchain
        fi

        # The unpinned bootstrap used through early May 2023 now resolves to
        # a libgcc-binaries revision without the historical i686 archive.
        # Seed the last revision published for this source epoch.  Later
        # snapshots retain their own bootstrap dependency choices.
        if [[ -f bootstrap ]] && \
           grep -q 'git clone https://github.com/mintsuki/libgcc-binaries.git' \
             bootstrap && \
           [[ "$(git show -s --format=%ct {base_commit})" -le 1683010186 ]] && \
           [[ ! -e libgcc-binaries ]]; then
          mkdir -p libgcc-binaries
          git -C libgcc-binaries init --quiet
          git -C libgcc-binaries remote add origin \
            https://github.com/mintsuki/libgcc-binaries.git
          git -C libgcc-binaries fetch --depth=1 origin \
            {HISTORICAL_BOOTSTRAP_LIBGCC_COMMIT}
          git -C libgcc-binaries checkout --detach FETCH_HEAD
        fi

        # The 2025 bootstrap pins nyu-efi on a Codeberg repository that no
        # longer permits anonymous fetches.  PicoEFI/PicoEFI is the public
        # GitHub mirror and retains the historical commit IDs.
        if [[ -f bootstrap ]] && \
           grep -q 'codeberg.org/osdev/nyu-efi.git' bootstrap; then
          sed -i \
            -e 's#https://codeberg.org/osdev/nyu-efi.git#https://github.com/PicoEFI/PicoEFI.git#g' \
            bootstrap
        fi

        # The 2022 Autoconf epoch cloned dependencies without commit pins.
        # Their current revisions are incompatible with these snapshots, and
        # mintsuki/cross-detect has disappeared.  Seed the last compatible
        # revisions and provide the small cross-detect interface before the
        # historical bootstrap script runs.  Newer pinned bootstrap scripts
        # do not contain AC_CONFIG_SUBDIRS([cross-detect]) and are untouched.
        if [[ -f bootstrap ]] && \
           [[ -f configure.ac ]] && \
           grep -q 'AC_CONFIG_SUBDIRS(\\[cross-detect\\])' configure.ac; then
          seed_historical_dependency() {{
            local directory="$1"
            local url="$2"
            local commit="$3"
            if [[ -e "$directory" ]]; then
              return
            fi
            mkdir -p "$directory"
            git -C "$directory" init --quiet
            git -C "$directory" remote add origin "$url"
            git -C "$directory" fetch --depth=1 origin "$commit"
            git -C "$directory" checkout --detach FETCH_HEAD
          }}

          seed_historical_dependency \
            freestanding-headers \
            https://github.com/mintsuki/freestanding-headers.git \
            {HISTORICAL_FREESTANDING_HEADERS_COMMIT}
          seed_historical_dependency \
            limine-efi \
            https://github.com/limine-bootloader/limine-efi.git \
            {HISTORICAL_LIMINE_EFI_COMMIT}
          seed_historical_dependency \
            libgcc-binaries \
            https://github.com/mintsuki/libgcc-binaries.git \
            {HISTORICAL_LIBGCC_COMMIT}
          if grep -q 'common/term' bootstrap; then
            seed_historical_dependency \
              common/term \
              https://github.com/limine-bootloader/terminal.git \
              {HISTORICAL_TERMINAL_COMMIT}
          fi

          mkdir -p cross-detect
          cat > cross-detect/configure <<'EOF_CROSS_DETECT'
#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${{TRIPLET:-}}" ]]; then
  # The parent Autoconf driver also visits this subdirectory recursively
  # after its explicit per-target probes; those recursive calls do not carry
  # a triplet and have no additional file to generate.
  exit 0
fi
triplet="${{TRIPLET}}"
architecture="${{triplet%%-*}}"

case "${{architecture}}" in
  i?86)
    default_cc=i686-linux-gnu-gcc
    default_ld=i686-linux-gnu-ld
    default_objcopy=i686-linux-gnu-objcopy
    default_objdump=i686-linux-gnu-objdump
    default_readelf=i686-linux-gnu-readelf
    ;;
  x86_64)
    default_cc=gcc
    default_ld=ld
    default_objcopy=objcopy
    default_objdump=objdump
    default_readelf=readelf
    ;;
  *)
    # Keep a useful fallback for non-x86 configure probes.  The profile's
    # supported production path is x86, while clang can still provide a
    # freestanding compiler command when a case explicitly requests it.
    default_cc="clang --target=${{triplet}}"
    default_ld=ld.lld
    default_objcopy=llvm-objcopy
    default_objdump=llvm-objdump
    default_readelf=llvm-readelf
    ;;
esac

cross_cc="${{CROSS_CC:-${{default_cc}}}}"
cross_ld="${{CROSS_LD:-${{default_ld}}}}"
cross_objcopy="${{CROSS_OBJCOPY:-${{default_objcopy}}}}"
cross_objdump="${{CROSS_OBJDUMP:-${{default_objdump}}}}"
cross_readelf="${{CROSS_READELF:-${{default_readelf}}}}"

for tool in "${{cross_cc%% *}}" "${{cross_ld%% *}}" "${{cross_objcopy%% *}}" \
            "${{cross_objdump%% *}}" "${{cross_readelf%% *}}"; do
  command -v "${{tool}}" >/dev/null
done

cat > "${{architecture}}-toolchain.mk" <<EOF_TOOLCHAIN
CROSS_CC ?= ${{cross_cc}}
export CROSS_CC
CROSS_LD ?= ${{cross_ld}}
export CROSS_LD
CROSS_OBJCOPY ?= ${{cross_objcopy}}
export CROSS_OBJCOPY
CROSS_OBJDUMP ?= ${{cross_objdump}}
export CROSS_OBJDUMP
CROSS_READELF ?= ${{cross_readelf}}
export CROSS_READELF
CROSS_LD_HAS_NO_PIE ?= yes
export CROSS_LD_HAS_NO_PIE
EOF_TOOLCHAIN
EOF_CROSS_DETECT
          chmod +x cross-detect/configure
        fi

        {_legacy_toolchain_links()}
        """
    ).strip()


def _snapshot_source_script() -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        rm -rf .git
        git init --quiet
        git config user.email setup@local.invalid
        git config user.name env-builder
        git config gc.auto 0
        git add -A -- .
        git commit --quiet -m "source baseline snapshot"
        """
    ).strip()


class LimineImageBase(ImageBase):

    def dockerfile(self) -> str:
        package_install = "\n".join(
            [
                "RUN apt-get -o Acquire::Check-Date=false update && \\",
                "    apt-get install -y --no-install-recommends "
                f"{_base_os_packages()} && \\",
                "    rm -rf /var/lib/apt/lists/*",
            ]
        )
        repository_clone = "\n".join(
            [
                "RUN mkdir -p /workspace && \\",
                f"    git clone --no-single-branch https://github.com/{REPO}.git {self.workdir} && \\",
                f"    git -C {self.workdir} fetch --no-tags origin "
                f"{UNADVERTISED_CANDIDATE_COMMIT} && \\",
                f"    git -C {self.workdir} update-ref "
                "refs/hwe/candidate-pr-552 FETCH_HEAD",
            ]
        )
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                package_install,
                _echfs_utils_install(),
                _toolchain_probe(),
                repository_clone,
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class LimineImageDefault(ImageDefault):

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
                _snapshot_source_script(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class LimineTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return LimineImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return LimineImageDefault(self.get_profile(profile_name), task)


template = LimineTemplate()
