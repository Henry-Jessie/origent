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


REPO = "oreboot/oreboot"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "rust:1.85-bookworm"

LEGACY_DEFAULT_TOOLCHAIN = "nightly-2020-04-22"
LEGACY_TOOLCHAINS = (
    "nightly-2019-05-25",
    "nightly-2020-02-26",
    "nightly-2020-04-22",
    "nightly-2020-10-25",
)
PINNED_MAKE_TOOLCHAINS = (
    "nightly-2020-10-25",
    "nightly-2021-09-09",
    "nightly-2021-10-21",
    "nightly-2022-01-11",
)
WORKSPACE_TOOLCHAINS = (
    "nightly-2024-01-10",
    "nightly-2024-10-15",
    "nightly-2025-03-01",
)
WORKSPACE_HOST_TOOLCHAINS = ("1.73.0", "1.74.0", "1.78.0", "1.85.0")

PROFILES = {
    "legacy-unpinned": Profile(
        name="legacy-unpinned",
        image_name="hwe-oreboot-legacy-unpinned:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
    "pinned-make": Profile(
        name="pinned-make",
        image_name="hwe-oreboot-pinned-make:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
    "workspace-xtask": Profile(
        name="workspace-xtask",
        image_name="hwe-oreboot-workspace-xtask:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch openssh-client "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils rsync "
        "build-essential pkg-config cmake ninja-build autoconf automake libtool "
        "clang lld llvm libclang-dev libssl-dev libudev-dev uuid-dev "
        "bc flex bison nasm acpica-tools device-tree-compiler "
        "python3 python3-venv python3-pip python3-yaml procps less time "
        "qemu-system-arm qemu-system-x86 qemu-system-misc "
        "gcc-arm-none-eabi binutils-arm-none-eabi "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf "
        "gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu"
    )


def _runtime_env(profile_name: str) -> str:
    registry_protocol = "sparse" if profile_name == "workspace-xtask" else "git"
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            CARGO_HOME=/usr/local/cargo \\
            RUSTUP_HOME=/usr/local/rustup \\
            CARGO_NET_GIT_FETCH_WITH_CLI=true \\
            CARGO_REGISTRIES_CRATES_IO_PROTOCOL={registry_protocol} \\
            CARGO_HTTP_TIMEOUT=600 \\
            CARGO_HTTP_MULTIPLEXING=false \\
            CARGO_TERM_COLOR=never \\
            RUST_BACKTRACE=1 \\
            OREBOOT={WORKDIR} \\
            OREBOOT_PROFILE={profile_name} \\
            OREBOOT_LEGACY_DEFAULT_TOOLCHAIN={LEGACY_DEFAULT_TOOLCHAIN} \\
            PATH=/usr/local/cargo/bin:$PATH
        """
    ).strip()


def _install_toolchain(
    toolchain: str,
    *,
    targets: tuple[str, ...] = (),
    llvm_tools: bool = False,
) -> str:
    args = [
        f"rustup toolchain install {toolchain}",
        "--profile minimal",
        "--component rust-src",
    ]
    if llvm_tools:
        args.extend(
            (
                "--component llvm-tools-preview",
                "--component rustfmt",
                "--component clippy",
            )
        )
    args.extend(f"--target {target}" for target in targets)
    return " \\\n              ".join(args)


def _rust_bootstrap(profile_name: str) -> str:
    riscv_targets = (
        "riscv32imc-unknown-none-elf",
        "riscv64imac-unknown-none-elf",
        "riscv64gc-unknown-none-elf",
    )
    if profile_name == "legacy-unpinned":
        installs = [
            _install_toolchain(toolchain)
            for toolchain in LEGACY_TOOLCHAINS[:2]
        ]
        installs.extend(
            _install_toolchain(
                toolchain,
                targets=riscv_targets,
                llvm_tools=True,
            )
            for toolchain in LEGACY_TOOLCHAINS[2:]
        )
        checks = [f"cargo +{toolchain} --version" for toolchain in LEGACY_TOOLCHAINS]
    elif profile_name == "pinned-make":
        extended_targets = riscv_targets + (
            "aarch64-unknown-none-softfloat",
            "armv7a-none-eabi",
            "armv7r-none-eabi",
        )
        installs = [
            _install_toolchain(
                toolchain,
                targets=(riscv_targets if toolchain == "nightly-2020-10-25" else extended_targets),
                llvm_tools=True,
            )
            for toolchain in PINNED_MAKE_TOOLCHAINS
        ]
        checks = [
            f"cargo +{toolchain} --version"
            for toolchain in PINNED_MAKE_TOOLCHAINS
        ]
    elif profile_name == "workspace-xtask":
        installs = [
            _install_toolchain(
                toolchain,
                targets=riscv_targets + ("aarch64-unknown-none-softfloat",),
                llvm_tools=True,
            )
            for toolchain in WORKSPACE_TOOLCHAINS
        ]
        installs.extend(
            f"rustup toolchain install {toolchain} --profile minimal"
            for toolchain in WORKSPACE_HOST_TOOLCHAINS
        )
        checks = [
            f"cargo +{toolchain} --version"
            for toolchain in (*WORKSPACE_TOOLCHAINS, *WORKSPACE_HOST_TOOLCHAINS)
        ]
    else:
        raise KeyError(f"unsupported oreboot profile: {profile_name}")

    commands = ["rustup set profile minimal", *installs]
    commands.extend(
        [
            "ln -sf /usr/local/cargo/bin/rustup /usr/local/bin/rustup",
            "ln -sf /usr/local/cargo/bin/rustc /usr/local/bin/rustc",
            "ln -sf /usr/local/cargo/bin/cargo /usr/local/bin/cargo",
            *checks,
        ]
    )
    return "RUN set -eux; \\\n            " + "; \\\n            ".join(commands)


def _historical_cargo_bootstrap(profile_name: str) -> str:
    if profile_name == "workspace-xtask":
        return ""
    return dedent(
        """
        RUN set -eux; \\
            registry_index=/usr/local/cargo/registry/index/github.com-1ecc6299db9ec823; \\
            mirror_root=/opt/oreboot-cargo-git-mirrors; \\
            mkdir -p /usr/local/cargo/registry/index "$mirror_root"; \\
            git clone --depth 1 \\
              https://github.com/rust-lang/crates.io-index \\
              "$registry_index"; \\
            git clone --mirror "$registry_index" \\
              "$mirror_root/crates.io-index.git"; \\
            git -C "$registry_index" remote set-url origin \\
              file:///opt/oreboot-cargo-git-mirrors/crates.io-index.git; \\
            git clone --mirror https://github.com/clap-rs/clap \\
              "$mirror_root/clap.git"; \\
            git clone --mirror https://github.com/gurry/efi \\
              "$mirror_root/efi.git"; \\
            git clone --mirror https://github.com/orangecms/rustsbi \\
              "$mirror_root/rustsbi.git"; \\
            git config --system \\
              'url.file:///opt/oreboot-cargo-git-mirrors/crates.io-index.git.insteadOf' \\
              'https://github.com/rust-lang/crates.io-index'; \\
            git config --system \\
              'url.file:///opt/oreboot-cargo-git-mirrors/clap.git.insteadOf' \\
              'https://github.com/clap-rs/clap'; \\
            git config --system \\
              'url.file:///opt/oreboot-cargo-git-mirrors/efi.git.insteadOf' \\
              'https://github.com/gurry/efi'; \\
            git config --system \\
              'url.file:///opt/oreboot-cargo-git-mirrors/rustsbi.git.insteadOf' \\
              'https://github.com/orangecms/rustsbi'
        """
    ).strip()


def _cargo_binutils_bootstrap(profile_name: str) -> str:
    # Repository builds invoke the target linker/objcopy binaries directly;
    # avoid installing a network-heavy cargo subcommand in every profile image.
    return ""


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    common = dedent(
        f"""
        echo "[oreboot {profile_name}] prepare {base_commit}"
        export OREBOOT={WORKDIR}

        if [[ -f rust-toolchain.toml || -f rust-toolchain ]]; then
          active_toolchain="$(rustup show active-toolchain | awk '{{print $1}}')"
        elif [[ -f Makefile ]] && grep -Eq '^TOOLCHAIN_VER[[:space:]]*:=[[:space:]]*nightly-' Makefile; then
          active_toolchain="$(sed -nE 's/^TOOLCHAIN_VER[[:space:]]*:=[[:space:]]*(nightly-[0-9-]+).*/\\1/p' Makefile | head -1)"
          rustup override set "$active_toolchain"
        else
          active_toolchain="$OREBOOT_LEGACY_DEFAULT_TOOLCHAIN"
          rustup override set "$active_toolchain"
        fi

        echo "[oreboot] active toolchain: $active_toolchain"
        rustc --version
        cargo --version
        dtc --version
        qemu-system-riscv64 --version | head -1
        """
    ).strip()

    if profile_name == "workspace-xtask":
        setup = dedent(
            """
            cargo metadata --format-version 1 --no-deps >/tmp/oreboot-cargo-metadata.json
            cargo test --manifest-path src/lib/layoutflash/Cargo.toml --lib --no-run
            """
        ).strip()
    else:
        setup = dedent(
            """
            manifest=""
            for candidate in \\
              src/lib/util/Cargo.toml \\
              src/drivers/model/Cargo.toml \\
              src/drivers/uart/Cargo.toml \\
              src/mainboard/emulation/qemu-armv7/Cargo.toml; do
              if [[ -f "$candidate" ]]; then
                manifest="$candidate"
                break
              fi
            done
            test -n "$manifest"
            cargo metadata --manifest-path "$manifest" \\
              --format-version 1 --no-deps >/tmp/oreboot-cargo-metadata.json
            if [[ "$manifest" == "src/lib/util/Cargo.toml" || \\
                  "$manifest" == "src/drivers/model/Cargo.toml" ]]; then
              cargo test --manifest-path "$manifest" --lib --no-run
            fi
            """
        ).strip()
    return "\n\n".join([common, setup])


class OrebootImageBase(ImageBase):

    def dockerfile(self) -> str:
        sections = [
            f"FROM {self.base_image}",
            "ENV DEBIAN_FRONTEND=noninteractive",
            (
                "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                "    rm -rf /var/lib/apt/lists/*"
            ),
            _historical_cargo_bootstrap(self.profile.name),
            _runtime_env(self.profile.name),
            _rust_bootstrap(self.profile.name),
            (
                "RUN ln -sf /usr/bin/llvm-objcopy /usr/local/bin/rust-objcopy && \\\n"
                "    ln -sf /usr/bin/llvm-objdump /usr/local/bin/rust-objdump"
            ),
            _cargo_binutils_bootstrap(self.profile.name),
            (
                "RUN mkdir -p /workspace && \\\n"
                f"    git clone --no-single-branch https://github.com/{REPO}.git {self.workdir} && \\\n"
                f"    test \"$(git -C {self.workdir} rev-list --all --count)\" -gt 700"
            ),
            f"WORKDIR {self.workdir}",
            'CMD ["/bin/bash"]',
        ]
        return "\n\n".join(section for section in sections if section)


class OrebootImageDefault(ImageDefault):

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
            self.profile.name,
            self.task.base_commit,
        )
        body = "\n\n".join(
            [
                self.checkout_source_script(),
                setup_script.rstrip(),
                self.prepared_snapshot_script(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]

    def checkout_source_script(self) -> str:
        return dedent(
            f"""
            #!/usr/bin/env bash
            set -euo pipefail

            cd {self.workdir}
            git checkout --force {self.task.base_commit}
            git clean -ffdqx

            git ls-tree -r {self.task.base_commit} | \
              awk '$1 == "160000" {{ print $3, $4 }}' OFS='|' \
              >/tmp/oreboot-gitlinks

            rm -rf .git
            git init
            git config user.email setup@local.invalid
            git config user.name env-builder
            git add -A -- .
            while IFS='|' read -r gitlink_sha gitlink_path; do
              if [[ -n "$gitlink_sha" && -n "$gitlink_path" ]]; then
                git update-index --add \
                  --cacheinfo "160000,$gitlink_sha,$gitlink_path"
              fi
            done </tmp/oreboot-gitlinks
            rm -f /tmp/oreboot-gitlinks
            git commit -m "source baseline snapshot"
            """
        ).strip()

    def prepared_snapshot_script(self) -> str:
        return prepared_snapshot_stage(
            workdir=self.workdir,
            base_commit_path=BASE_COMMIT_PATH,
        )


class OrebootTemplate(RepoTemplate):
    repo = REPO
    language = "rust"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return OrebootImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return OrebootImageDefault(self.get_profile(profile_name), task)


template = OrebootTemplate()
