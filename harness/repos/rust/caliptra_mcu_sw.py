from __future__ import annotations

from dataclasses import dataclass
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


REPO = "chipsalliance/caliptra-mcu-sw"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "rust:bookworm"
RECOVERED_PR_REF = "refs/pull/51/head"
RECOVERED_BASE_COMMIT = "163e09522c3e0d75c6b51a48724103c687b9945b"


@dataclass(frozen=True)
class RustEpoch:
    channel: str
    targets: tuple[str, ...]


RUST_EPOCHS = {
    "nightly_2024_10": RustEpoch(
        channel="nightly-2024-10-01",
        targets=(
            "x86_64-unknown-linux-gnu",
            "riscv32imc-unknown-none-elf",
        ),
    ),
    "nightly_2025_02": RustEpoch(
        channel="nightly-2025-02-15",
        targets=(
            "x86_64-unknown-linux-gnu",
            "riscv32imc-unknown-none-elf",
            "aarch64-unknown-linux-gnu",
        ),
    ),
    "stable_1_85": RustEpoch(
        channel="1.85",
        targets=(
            "x86_64-unknown-linux-gnu",
            "riscv32imc-unknown-none-elf",
            "aarch64-unknown-linux-gnu",
        ),
    ),
}

PROFILES = {
    name: Profile(
        name=name,
        image_name=f"hwe-caliptra-mcu-sw-{name.replace('_', '-')}:v2",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    )
    for name in RUST_EPOCHS
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch openssh-client "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils procps less "
        "build-essential gcc-multilib gcc-riscv64-unknown-elf "
        "binutils-riscv64-unknown-elf "
        "cmake ninja-build clang libclang-dev flex bison libfl-dev "
        "pkg-config openssl libssl-dev "
        "libudev-dev libpci-dev libusb-1.0-0-dev "
        "python3 python3-venv python3-pip"
    )


def _runtime_env(epoch: RustEpoch) -> str:
    msrv_policy = "true" if epoch.channel.startswith("nightly-") else "false"
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            CARGO_HOME=/usr/local/cargo \\
            RUSTUP_HOME=/usr/local/rustup \\
            CARGO_NET_GIT_FETCH_WITH_CLI=true \\
            CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse \\
            CARGO_HTTP_TIMEOUT=600 \\
            CARGO_TERM_COLOR=never \\
            CARGO_INCREMENTAL=0 \\
            CARGO_BUILD_JOBS=1 \\
            CARGO_RESUME_ATTEMPTS=20 \\
            CARGO_RESOLVER_INCOMPATIBLE_RUST_VERSIONS=fallback \\
            CARGO_UNSTABLE_MSRV_POLICY={msrv_policy} \\
            CARGO_PROFILE_DEV_DEBUG=0 \\
            CARGO_PROFILE_TEST_DEBUG=0 \\
            OPENSSL_NO_VENDOR=1 \\
            RUST_BACKTRACE=1 \\
            CALIPTRA_MCU_PROFILE_TOOLCHAIN={epoch.channel} \\
            RUSTUP_TOOLCHAIN={epoch.channel} \\
            PATH=/usr/local/bin:/usr/local/cargo/bin:$PATH
        """
    ).strip()


def _rust_bootstrap(epoch: RustEpoch) -> str:
    components = " ".join(
        f"--component {component}"
        for component in ("clippy", "rust-src", "llvm-tools", "rustfmt", "rustc-dev")
    )
    targets = " ".join(f"--target {target}" for target in epoch.targets)
    return dedent(
        f"""
        RUN set -eux; \\
            rustup set profile minimal; \\
            rustup toolchain install {epoch.channel} --profile minimal \\
              {components} \\
              {targets}; \\
            rustup run {epoch.channel} rustc --version; \\
            rustup run {epoch.channel} cargo --version; \\
            rustup target list --toolchain {epoch.channel} --installed
        """
    ).strip()


def _cargo_resume_helper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -u

        attempt=1
        max_attempts=${CARGO_RESUME_ATTEMPTS:-20}
        while (( attempt <= max_attempts )); do
          /usr/local/cargo/bin/cargo "$@"
          rc=$?
          if (( rc != 143 )); then
            exit "$rc"
          fi
          echo "cargo terminated with 143; resuming ($attempt/$max_attempts)" >&2
          attempt=$((attempt + 1))
        done
        exit 143
        """
    ).strip()


def _profile_setup_script(base_commit: str, epoch: RustEpoch) -> str:
    return dedent(
        f"""
        echo "[caliptra-mcu-sw {epoch.channel}] prepare {base_commit}"

        active_toolchain="$(rustup show active-toolchain | awk '{{print $1}}')"
        if [[ "$active_toolchain" != {epoch.channel}* ]]; then
          echo "expected Rust {epoch.channel}, found $active_toolchain" >&2
          exit 20
        fi

        rustc --version
        cargo --version
        rustup target list --installed
        cargo metadata --locked --format-version 1 --no-deps \
          >/tmp/caliptra-mcu-sw-cargo-metadata.json

        if [[ -f registers/systemrdl/Cargo.toml ]]; then
          smoke_dir=/tmp/caliptra-systemrdl-smoke
          cp -a registers/systemrdl "$smoke_dir"
          sed -i 's/^same-file\\.workspace = true$/same-file = "1"/' \
            "$smoke_dir/Cargo.toml"
          /usr/local/bin/cargo-resume test \
            --manifest-path "$smoke_dir/Cargo.toml" --lib --no-run
        else
          echo "missing registers/systemrdl/Cargo.toml at {base_commit}" >&2
          exit 21
        fi
        """
    ).strip()


class CaliptraMcuSwImageBase(ImageBase):

    def dockerfile(self) -> str:
        epoch = RUST_EPOCHS[self.profile.name]
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(epoch),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} fetch --no-tags origin \\\n"
                    f"      {RECOVERED_PR_REF}:refs/hwe-selected/pr-51-head && \\\n"
                    f"    git -C {self.workdir} cat-file -e {RECOVERED_BASE_COMMIT}^{{commit}}"
                ),
                _rust_bootstrap(epoch),
                (
                    "RUN ln -sf /usr/local/cargo/bin/rustup /usr/local/bin/rustup && \\\n"
                    "    ln -sf /usr/local/cargo/bin/rustc /usr/local/bin/rustc && \\\n"
                    "    rm -f /usr/local/bin/cargo"
                ),
                "COPY cargo-resume /usr/local/bin/cargo",
                (
                    "RUN chmod 0755 /usr/local/bin/cargo && \\\n"
                    "    ln -sfn /usr/local/bin/cargo /usr/local/bin/cargo-resume"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [FileSpec("cargo-resume", _cargo_resume_helper() + "\n")]


class CaliptraMcuSwImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-caliptra-cargo-home,target=/opt/hwe-caliptra-cargo-home \
                HWE_CALIPTRA_CARGO_HOME_CACHE=/opt/hwe-caliptra-cargo-home \
                bash /home/prepare.sh && rm -f /home/prepare.sh

            WORKDIR {self.workdir}
            CMD ["/bin/bash"]
            """
        ).strip()

    def files(self) -> list[FileSpec]:
        epoch = RUST_EPOCHS[self.profile.name]
        setup_script = self.task.prepare_script.strip() or _profile_setup_script(
            self.task.base_commit,
            epoch,
        )
        body = "\n\n".join(
            [
                self.checkout_script(),
                setup_script.rstrip(),
                self.snapshot_script(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]

    def checkout_script(self) -> str:
        return dedent(
            f"""
            #!/usr/bin/env bash
            set -euo pipefail

            cd {self.workdir}
            git checkout --force {self.task.base_commit}
            """
        ).strip()

    def snapshot_script(self) -> str:
        return dedent(
            f"""
            cd {self.workdir}
            actual_commit="$(git rev-parse HEAD)"
            if [[ "$actual_commit" != {self.task.base_commit} ]]; then
              echo "prepare_script changed HEAD to $actual_commit" >&2
              exit 22
            fi

            if [[ -f .gitmodules ]]; then
              while IFS= read -r submodule_dir; do
                [[ -n "$submodule_dir" && -d "$submodule_dir" ]] || continue
                find "$submodule_dir" -name .git -type f -delete
              done < <(git config -f .gitmodules --get-regexp path | awk '{{print $2}}' || true)
            fi

            rm -rf .git
            git init
            git config user.email setup@local.invalid
            git config user.name env-builder
            git add -A -- .
            git commit --quiet -m "source and preparation baseline snapshot"
            """
        ).strip()


class CaliptraMcuSwTemplate(RepoTemplate):
    repo = REPO
    language = "rust"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return CaliptraMcuSwImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return CaliptraMcuSwImageDefault(self.get_profile(profile_name), task)


template = CaliptraMcuSwTemplate()
