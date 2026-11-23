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


REPO = "rustsbi/rustsbi"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "rust:1.88-bookworm"
LEGACY_TOOLCHAIN = "nightly-2020-09-25"
EARLY_LIBRARY_TOOLCHAIN = "nightly-2021-12-16"
LIBRARY_TOOLCHAIN = "1.85.0"
EARLY_PROTOTYPER_TOOLCHAIN = "nightly-2025-04-22"
PROTOTYPER_TOOLCHAIN = "nightly-2025-08-01"
PROTOTYPER_QEMU_VERSION = "10.1.0"
PROTOTYPER_QEMU_SHA256 = (
    "e0517349b50ca73ebec2fa85b06050d5c463ca65c738833bd8fc1f15f180be51"
)
RISCV_TARGETS = (
    "riscv32imac-unknown-none-elf",
    "riscv64imac-unknown-none-elf",
    "riscv64gc-unknown-none-elf",
)
PROFILES = {
    "legacy-platform": Profile(
        name="legacy-platform",
        image_name="hwe-rustsbi-legacy-platform:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
    "library-history": Profile(
        name="library-history",
        image_name="hwe-rustsbi-library-history:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
    "prototyper": Profile(
        name="prototyper",
        image_name="hwe-rustsbi-prototyper:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages(profile_name: str) -> str:
    packages = (
        "git git-lfs ca-certificates bash curl wget jq patch openssh-client "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "build-essential pkg-config cmake ninja-build autoconf automake libtool "
        "clang lld llvm python3 python3-venv python3-pip python3-yaml procps less "
        "qemu-system-misc device-tree-compiler gcc-riscv64-unknown-elf "
        "binutils-riscv64-unknown-elf libssl-dev libudev-dev libusb-1.0-0-dev"
    )
    if profile_name == "prototyper":
        packages += (
            " libglib2.0-dev libpixman-1-dev libslirp-dev libfdt-dev "
            "zlib1g-dev meson"
        )
    return packages


def _qemu_bootstrap(profile_name: str) -> str:
    if profile_name != "prototyper":
        return ""
    return dedent(
        f"""
        RUN set -eux; \
            curl --fail --location --retry 3 \
              --output /tmp/qemu-{PROTOTYPER_QEMU_VERSION}.tar.xz \
              https://download.qemu.org/qemu-{PROTOTYPER_QEMU_VERSION}.tar.xz; \
            echo "{PROTOTYPER_QEMU_SHA256}  /tmp/qemu-{PROTOTYPER_QEMU_VERSION}.tar.xz" \
              | sha256sum -c -; \
            mkdir -p /tmp/qemu-source; \
            tar -xJf /tmp/qemu-{PROTOTYPER_QEMU_VERSION}.tar.xz \
              -C /tmp/qemu-source --strip-components=1; \
            cd /tmp/qemu-source; \
            ./configure \
              --prefix=/usr/local \
              --target-list=riscv64-softmmu \
              --enable-slirp \
              --disable-download \
              --disable-docs \
              --disable-gtk \
              --disable-sdl \
              --disable-vnc \
              --disable-curl \
              --disable-libssh \
              --disable-cap-ng \
              --disable-seccomp \
              --disable-fuse \
              --disable-bpf \
              --disable-libnfs \
              --disable-libusb \
              --disable-opengl \
              --disable-virglrenderer \
              --disable-rdma \
              --disable-werror; \
            ninja -C build -j8; \
            ninja -C build install; \
            cd /; \
            rm -rf /tmp/qemu-source \
              /tmp/qemu-{PROTOTYPER_QEMU_VERSION}.tar.xz; \
            qemu-system-riscv64 --version \
              | grep -F "QEMU emulator version {PROTOTYPER_QEMU_VERSION}"
        """
    ).strip()


def _runtime_env(profile_name: str) -> str:
    registry_protocol = "sparse" if profile_name == "prototyper" else "git"
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            CARGO_HOME=/usr/local/cargo \\
            RUSTUP_HOME=/usr/local/rustup \\
            CARGO_NET_GIT_FETCH_WITH_CLI=true \\
            CARGO_REGISTRIES_CRATES_IO_PROTOCOL={registry_protocol} \\
            CARGO_HTTP_TIMEOUT=600 \\
            CARGO_TERM_COLOR=never \\
            RUST_BACKTRACE=1 \\
            RUSTSBI_PROFILE={profile_name} \\
            RUSTSBI_LEGACY_TOOLCHAIN={LEGACY_TOOLCHAIN} \\
            RUSTSBI_EARLY_LIBRARY_TOOLCHAIN={EARLY_LIBRARY_TOOLCHAIN} \\
            RUSTSBI_LIBRARY_TOOLCHAIN={LIBRARY_TOOLCHAIN} \\
            RUSTSBI_EARLY_PROTOTYPER_TOOLCHAIN={EARLY_PROTOTYPER_TOOLCHAIN} \\
            RUSTSBI_PROTOTYPER_TOOLCHAIN={PROTOTYPER_TOOLCHAIN} \\
            PATH=/usr/local/cargo/bin:$PATH
        """
    ).strip()


def _install_toolchain(
    toolchain: str,
    *,
    components: tuple[str, ...] = (),
    targets: tuple[str, ...] = (),
) -> str:
    args = [f"rustup toolchain install {toolchain}", "--profile minimal"]
    args.extend(f"--component {component}" for component in components)
    args.extend(f"--target {target}" for target in targets)
    return " \\\n              ".join(args)


def _rust_bootstrap(profile_name: str) -> str:
    if profile_name == "legacy-platform":
        installs = [
            _install_toolchain(
                LEGACY_TOOLCHAIN,
                components=("rust-src",),
                targets=RISCV_TARGETS,
            )
        ]
        checks = [f"cargo +{LEGACY_TOOLCHAIN} --version"]
    elif profile_name == "library-history":
        installs = [
            _install_toolchain(
                EARLY_LIBRARY_TOOLCHAIN,
                components=("rust-src",),
                targets=RISCV_TARGETS[:2],
            ),
            _install_toolchain(
                LIBRARY_TOOLCHAIN,
                components=("rustfmt", "clippy"),
                targets=RISCV_TARGETS[:2],
            ),
        ]
        checks = [
            f"cargo +{EARLY_LIBRARY_TOOLCHAIN} --version",
            f"cargo +{LIBRARY_TOOLCHAIN} --version",
        ]
    elif profile_name == "prototyper":
        installs = [
            _install_toolchain(
                EARLY_PROTOTYPER_TOOLCHAIN,
                components=("rust-src", "rustfmt", "clippy", "llvm-tools-preview"),
                targets=RISCV_TARGETS,
            ),
            _install_toolchain(
                PROTOTYPER_TOOLCHAIN,
                components=("rust-src", "rustfmt", "clippy", "llvm-tools-preview"),
                targets=RISCV_TARGETS,
            ),
        ]
        checks = [
            f"cargo +{EARLY_PROTOTYPER_TOOLCHAIN} --version",
            f"cargo +{PROTOTYPER_TOOLCHAIN} --version",
        ]
    else:
        raise KeyError(f"unsupported RustSBI profile: {profile_name}")

    commands = ["rustup set profile minimal", *installs]
    commands.append("ln -sf /usr/bin/llvm-objcopy /usr/local/bin/rust-objcopy")
    commands.extend(
        [
            "ln -sf /usr/local/cargo/bin/rustup /usr/local/bin/rustup",
            "ln -sf /usr/local/cargo/bin/rustc /usr/local/bin/rustc",
            "ln -sf /usr/local/cargo/bin/cargo /usr/local/bin/cargo",
            *checks,
        ]
    )
    return "RUN set -eux; \\\n            " + "; \\\n            ".join(commands)


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    common = dedent(
        f"""
        echo "[rustsbi {profile_name}] prepare {base_commit}"
        git submodule status
        """
    ).strip()
    if profile_name == "legacy-platform":
        setup = dedent(
            """
            sed -i 's|"platform/\\*"|"rustsbi"|' Cargo.toml
            export CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse
            RUSTUP_TOOLCHAIN=1.88.0 cargo generate-lockfile
            RUSTUP_TOOLCHAIN=1.88.0 cargo update -p embedded-hal --precise 1.0.0-alpha.1
            RUSTUP_TOOLCHAIN=1.88.0 cargo update -p lazy_static --precise 1.4.0
            RUSTUP_TOOLCHAIN=1.88.0 cargo update -p regex --precise 1.5.4
            RUSTUP_TOOLCHAIN=1.88.0 cargo update -p memchr --precise 2.4.1
            RUSTUP_TOOLCHAIN=1.88.0 cargo update -p nb@1.1.0 --precise 1.0.0
            RUSTUP_TOOLCHAIN=1.88.0 cargo vendor --versioned-dirs \
              /opt/rustsbi-vendor > /tmp/rustsbi-vendor-config.toml
            mkdir -p .cargo
            cp /tmp/rustsbi-vendor-config.toml .cargo/config.toml
            rm -f Cargo.lock
            export RUSTUP_TOOLCHAIN="$RUSTSBI_LEGACY_TOOLCHAIN"
            rustc --version
            cargo --version
            cargo metadata --offline --format-version 1 --no-deps >/tmp/rustsbi-cargo-metadata.json
            cargo build --offline -p rustsbi --target riscv64imac-unknown-none-elf
            """
        ).strip()
    elif profile_name == "library-history":
        setup = dedent(
            """
            if [[ -f src/lib.rs ]] && grep -q '#!\[feature(ptr_metadata)\]' src/lib.rs; then
              export CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse
              if grep -Eq '^riscv[[:space:]]*=[[:space:]]*"(\^)?0\.9\.0"' Cargo.toml; then
                riscv_source=/opt/rustsbi-riscv-0.9.0
                rm -rf "$riscv_source"
                mkdir -p "$riscv_source"
                curl --fail --silent --show-error --location --retry 3 \
                  --output /tmp/riscv-0.9.0.crate \
                  https://static.crates.io/crates/riscv/riscv-0.9.0.crate
                expected_checksum="$(curl --fail --silent --show-error --location --retry 3 \
                  https://index.crates.io/ri/sc/riscv | \
                  jq -r 'select(.vers == "0.9.0") | .cksum')"
                actual_checksum="$(sha256sum /tmp/riscv-0.9.0.crate | cut -d' ' -f1)"
                test -n "$expected_checksum"
                test "$actual_checksum" = "$expected_checksum"
                tar -xzf /tmp/riscv-0.9.0.crate -C "$riscv_source" --strip-components=1
                printf '\n[patch.crates-io]\nriscv = { path = "%s" }\n' \
                  "$riscv_source" >> Cargo.toml
              fi
              cargo +"$RUSTSBI_LIBRARY_TOOLCHAIN" generate-lockfile
              if cargo +"$RUSTSBI_LIBRARY_TOOLCHAIN" tree -p regex >/dev/null 2>&1; then
                cargo +"$RUSTSBI_LIBRARY_TOOLCHAIN" update -p regex --precise 1.5.4
              fi
              if cargo +"$RUSTSBI_LIBRARY_TOOLCHAIN" tree -p memchr >/dev/null 2>&1; then
                cargo +"$RUSTSBI_LIBRARY_TOOLCHAIN" update -p memchr --precise 2.4.1
              fi
              if cargo +"$RUSTSBI_LIBRARY_TOOLCHAIN" tree -p nb@1.1.0 >/dev/null 2>&1; then
                cargo +"$RUSTSBI_LIBRARY_TOOLCHAIN" update -p nb@1.1.0 --precise 1.0.0
              fi
              cargo +"$RUSTSBI_LIBRARY_TOOLCHAIN" vendor --versioned-dirs \
                /opt/rustsbi-vendor > /tmp/rustsbi-vendor-config.toml
              mkdir -p .cargo
              cp /tmp/rustsbi-vendor-config.toml .cargo/config.toml
              rm -f Cargo.lock
              export RUSTUP_TOOLCHAIN="$RUSTSBI_EARLY_LIBRARY_TOOLCHAIN"
              rustc --version
              cargo --version
              cargo metadata --offline --format-version 1 --no-deps >/tmp/rustsbi-cargo-metadata.json
              cargo build --offline --target riscv64imac-unknown-none-elf
            else
              export RUSTUP_TOOLCHAIN="$RUSTSBI_LIBRARY_TOOLCHAIN"
              export CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse
              rustc --version
              cargo --version
              cargo metadata --format-version 1 --no-deps >/tmp/rustsbi-cargo-metadata.json
              cargo test -p rustsbi --lib --no-run
            fi
            """
        ).strip()
    elif profile_name == "prototyper":
        setup = dedent(
            """
            if grep -q 'nightly-2025-08-01' rust-toolchain.toml; then
              export RUSTUP_TOOLCHAIN="$RUSTSBI_PROTOTYPER_TOOLCHAIN"
            else
              export RUSTUP_TOOLCHAIN="$RUSTSBI_EARLY_PROTOTYPER_TOOLCHAIN"
            fi
            rustc --version
            cargo --version
            rust-objcopy --version
            qemu-system-riscv64 --version | head -1
            cargo metadata --format-version 1 --no-deps >/tmp/rustsbi-cargo-metadata.json
            cargo test -p rustsbi --lib --no-run
            """
        ).strip()
    else:
        raise KeyError(f"unsupported RustSBI profile: {profile_name}")
    return "\n\n".join([common, setup])


class RustSbiImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(self.profile.name),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages(self.profile.name)} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                _qemu_bootstrap(self.profile.name),
                _rust_bootstrap(self.profile.name),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    test \"$(git -C {self.workdir} rev-list --all --count)\" -gt 1000"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class RustSbiImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        cache_key = (
            f"hwe-rustsbi-{self.profile.name}-"
            f"{self.task.base_commit[:12]}"
        )
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id={cache_key}-registry,target=/opt/hwe-cargo-registry-cache,sharing=locked \\
                --mount=type=cache,id={cache_key}-git,target=/opt/hwe-cargo-git-cache,sharing=locked \\
                --mount=type=cache,id={cache_key}-target,target=/opt/hwe-cargo-target-cache,sharing=locked \\
                mkdir -p /usr/local/cargo/registry /usr/local/cargo/git && \\
                if [ -z "$(ls -A /opt/hwe-cargo-registry-cache)" ]; then cp -a /usr/local/cargo/registry/. /opt/hwe-cargo-registry-cache/; fi && \\
                if [ -z "$(ls -A /opt/hwe-cargo-git-cache)" ]; then cp -a /usr/local/cargo/git/. /opt/hwe-cargo-git-cache/; fi && \\
                if [ -d {self.workdir}/target ] && [ -z "$(ls -A /opt/hwe-cargo-target-cache)" ]; then cp -a {self.workdir}/target/. /opt/hwe-cargo-target-cache/; fi && \\
                rm -rf /usr/local/cargo/registry /usr/local/cargo/git && \\
                ln -s /opt/hwe-cargo-registry-cache /usr/local/cargo/registry && \\
                ln -s /opt/hwe-cargo-git-cache /usr/local/cargo/git && \\
                rm -rf {self.workdir}/target && \\
                ln -s /opt/hwe-cargo-target-cache {self.workdir}/target && \\
                bash /home/prepare.sh && \\
                rm -f /usr/local/cargo/registry /usr/local/cargo/git && \\
                mkdir -p /usr/local/cargo/registry /usr/local/cargo/git && \\
                cp -a /opt/hwe-cargo-registry-cache/. /usr/local/cargo/registry/ && \\
                cp -a /opt/hwe-cargo-git-cache/. /usr/local/cargo/git/ && \\
                rm -rf {self.workdir}/target && \\
                mkdir -p {self.workdir}/target && \\
                cp -a /opt/hwe-cargo-target-cache/. {self.workdir}/target/ && \\
                rm -f /home/prepare.sh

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

            rm -rf .git
            git init
            git config user.email setup@local.invalid
            git config user.name env-builder
            git add -A -- .
            git commit -m "source baseline snapshot"
            """
        ).strip()

    def prepared_snapshot_script(self) -> str:
        return prepared_snapshot_stage(
            workdir=self.workdir,
            base_commit_path=BASE_COMMIT_PATH,
        )


class RustSbiTemplate(RepoTemplate):
    repo = REPO
    language = "rust"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return RustSbiImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return RustSbiImageDefault(self.get_profile(profile_name), task)


template = RustSbiTemplate()
