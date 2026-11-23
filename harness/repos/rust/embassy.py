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


REPO = "embassy-rs/embassy"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "rust:bookworm"
PRE_PIN_TOOLCHAIN = "nightly-2021-05-07"
PROFILES = {
    "rustup-history": Profile(
        name="rustup-history",
        image_name="hwe-embassy-rustup-history:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch openssh-client "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "build-essential pkg-config cmake ninja-build autoconf automake libtool "
        "python3 python3-venv python3-pip python3-yaml procps less "
        "gcc-arm-none-eabi binutils-arm-none-eabi libudev-dev libusb-1.0-0-dev"
    )


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            CARGO_HOME=/usr/local/cargo \\
            RUSTUP_HOME=/usr/local/rustup \\
            CARGO_NET_GIT_FETCH_WITH_CLI=true \\
            CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse \\
            CARGO_HTTP_TIMEOUT=600 \\
            CARGO_TERM_COLOR=never \\
            RUST_BACKTRACE=1 \\
            EMBASSY_PRE_PIN_TOOLCHAIN={PRE_PIN_TOOLCHAIN} \\
            PATH=/usr/local/cargo/bin:$PATH
        """
    ).strip()


def _rust_bootstrap() -> str:
    return dedent(
        f"""
        RUN set -eux; \\
            rustup set profile minimal; \\
            rustup toolchain install {PRE_PIN_TOOLCHAIN} --profile minimal \\
              --component rust-src --component rustfmt \\
              --target thumbv6m-none-eabi --target thumbv7em-none-eabi; \\
            ln -sf /usr/local/cargo/bin/rustup /usr/local/bin/rustup; \\
            ln -sf /usr/local/cargo/bin/rustc /usr/local/bin/rustc; \\
            ln -sf /usr/local/cargo/bin/cargo /usr/local/bin/cargo; \\
            rustc --version; \\
            cargo --version; \\
            cargo +{PRE_PIN_TOOLCHAIN} --version
        """
    ).strip()


def _legacy_registry_bootstrap() -> str:
    return dedent(
        """
        RUN mkdir -p /usr/local/cargo/registry/index && \\
            git clone --depth 1 \\
              https://github.com/rust-lang/crates.io-index \\
              /usr/local/cargo/registry/index/github.com-1ecc6299db9ec823
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[embassy rustup-history] prepare {base_commit}"

        if [[ ! -f rust-toolchain.toml && ! -f rust-toolchain ]]; then
          rustup override set "$EMBASSY_PRE_PIN_TOOLCHAIN"
        fi

        rustup show active-toolchain
        rustc --version
        cargo --version
        active_toolchain="$(rustup show active-toolchain | awk '{{print $1}}')"

        if [[ -f embassy-sync/Cargo.toml ]]; then
          if [[ "$active_toolchain" == nightly-* ]]; then
            cargo generate-lockfile --manifest-path embassy-sync/Cargo.toml \\
              -Z minimal-versions
          fi
          cargo metadata --manifest-path embassy-sync/Cargo.toml \\
            --format-version 1 --no-deps >/tmp/embassy-cargo-metadata.json
          cargo test --manifest-path embassy-sync/Cargo.toml --lib --no-run
        elif [[ -f embassy/Cargo.toml ]]; then
          workspace_manifest=/tmp/embassy-root-Cargo.toml
          mv Cargo.toml "$workspace_manifest"
          restore_workspace_manifest() {{
            mv "$workspace_manifest" Cargo.toml
          }}
          trap restore_workspace_manifest EXIT
          if [[ "$active_toolchain" == nightly-* ]]; then
            cargo generate-lockfile --manifest-path embassy/Cargo.toml \\
              -Z minimal-versions
          fi
          cargo metadata --manifest-path embassy/Cargo.toml \\
            --format-version 1 --no-deps >/tmp/embassy-cargo-metadata.json
          cargo build --manifest-path embassy/Cargo.toml \\
            --target thumbv7em-none-eabi
          restore_workspace_manifest
          trap - EXIT
        else
          echo "[embassy rustup-history] no supported core crate at {base_commit}" >&2
          exit 20
        fi
        """
    ).strip()


class EmbassyImageBase(ImageBase):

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
                _rust_bootstrap(),
                _legacy_registry_bootstrap(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                (
                    "RUN git clone --mirror \\\n"
                    "    https://github.com/embassy-rs/stm32-data.git \\\n"
                    "    /opt/embassy-stm32-data.git"
                ),
                (
                    f"RUN git -C {self.workdir} fetch --no-tags origin \\\n"
                    "    426fb0eb9c6a1cfcfd68161e48d7f0e0b3306ffc:refs/hwe-selected/base-426fb0eb9c6a \\\n"
                    "    452457b342720d3bad986f7f58d49a941deed6ca:refs/hwe-selected/base-452457b34272 \\\n"
                    "    8d2dca24dc9816848a3de66da7bdd41a6e8c9dd3:refs/hwe-selected/base-8d2dca24dc98 \\\n"
                    "    b509aae5d3df63b96a2b7b013db37f06a6d5f756:refs/hwe-selected/base-b509aae5d3df \\\n"
                    "    f1683cd7efd1dfe5392edaf7f6d5625664958cc5:refs/hwe-selected/base-f1683cd7efd1"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class EmbassyImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-embassy-rustup-downloads,target=/usr/local/rustup/downloads \
                bash /home/prepare.sh && rm -f /home/prepare.sh

            WORKDIR {self.workdir}
            CMD ["/bin/bash"]
            """
        ).strip()

    def files(self) -> list[FileSpec]:
        prepare_script = self.task.prepare_script.strip()
        setup_script = prepare_script or _profile_setup_script(
            self.task.base_commit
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

            stm32_data_sha="$(git ls-tree {self.task.base_commit} stm32-data | awk '$2 == "commit" {{ print $3 }}')"
            if [[ -n "$stm32_data_sha" ]]; then
              rm -rf stm32-data
              git clone --no-hardlinks /opt/embassy-stm32-data.git stm32-data
              git -C stm32-data checkout --detach "$stm32_data_sha"
            fi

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


class EmbassyTemplate(RepoTemplate):
    repo = REPO
    language = "rust"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return EmbassyImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return EmbassyImageDefault(self.get_profile(profile_name), task)


template = EmbassyTemplate()
