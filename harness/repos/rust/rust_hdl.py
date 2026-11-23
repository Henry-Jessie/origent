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


REPO = "VHDL-LS/rust_hdl"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
LEGACY_TOOLCHAIN = "1.87"
STABLE_TOOLCHAIN = "1.98"

# The project has used the stable channel throughout its candidate history.
# Rust 1.98 rejects legacy macro syntax used by the 2020-2025 sources; keep a
# Rust 1.87 profile for those bases and use 1.98 for the compatible 2018 and
# post-2025 workspaces.
PROFILES = {
    "legacy": Profile(
        name="legacy",
        image_name="hwe-rust-hdl-legacy:v1",
        base_image=f"rust:{LEGACY_TOOLCHAIN}-bookworm",
        workdir=WORKDIR,
    ),
    "stable": Profile(
        name="stable",
        image_name="hwe-rust-hdl-stable:v1",
        base_image=f"rust:{STABLE_TOOLCHAIN}-bookworm",
        workdir=WORKDIR,
    ),
}


def _base_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch openssh-client "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils procps less "
        "build-essential pkg-config python3 python3-venv python3-pip"
    )


def _runtime_env(toolchain: str) -> str:
    compatibility_flags = (
        "            RUSTFLAGS=-Ainvalid_reference_casting \\\n"
        if toolchain == LEGACY_TOOLCHAIN
        else ""
    )
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            CARGO_HOME=/usr/local/cargo \\
            RUSTUP_HOME=/usr/local/rustup \\
            CARGO_NET_GIT_FETCH_WITH_CLI=true \\
            CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse \\
            CARGO_HTTP_TIMEOUT=600 \\
            CARGO_TERM_COLOR=never \\
            CARGO_INCREMENTAL=0 \\
            CARGO_BUILD_JOBS=1 \\
            RUST_BACKTRACE=1 \\
            RUSTUP_TOOLCHAIN={toolchain} \\
{compatibility_flags}            PATH=/usr/local/cargo/bin:$PATH
        """
    ).strip()


def _rust_bootstrap(toolchain: str) -> str:
    return dedent(
        f"""
        RUN set -eux; \\
            rustup set profile minimal; \\
            rustup toolchain install {toolchain} --profile minimal \\
              --component rustfmt --component clippy; \\
            rustup default {toolchain}; \\
            ln -sf /usr/local/cargo/bin/rustup /usr/local/bin/rustup; \\
            ln -sf /usr/local/cargo/bin/rustc /usr/local/bin/rustc; \\
            ln -sf /usr/local/cargo/bin/cargo /usr/local/bin/cargo; \\
            ln -sf /usr/local/cargo/bin/rustfmt /usr/local/bin/rustfmt; \\
            rustc --version; \\
            cargo --version; \\
            rustup show active-toolchain
        """
    ).strip()


def _cargo_resume_helper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -uo pipefail

        attempt=1
        max_attempts=${CARGO_RESUME_ATTEMPTS:-20}
        while (( attempt <= max_attempts )); do
          "$@"
          rc=$?
          if (( rc != 143 )); then
            exit "$rc"
          fi
          echo "[cargo-resume] command received 143; resuming ($attempt/$max_attempts)" >&2
          attempt=$((attempt + 1))
        done
        exit 143
        """
    ).strip()


def _profile_setup_script(base_commit: str, profile_name: str) -> str:
    return dedent(
        f"""
        echo "[rust_hdl {profile_name}] prepare {base_commit}"
        actual_commit="$(git rev-parse HEAD)"
        if [[ "$actual_commit" != "{base_commit}" ]]; then
          echo "checkout mismatch: expected {base_commit}, found $actual_commit" >&2
          exit 20
        fi

        rustup show active-toolchain
        rustc --version
        cargo --version

        # The profile-level dependency guard runs before this default setup
        # script (and before custom case scripts), normalizing lockless epochs.
        cargo-resume cargo metadata --format-version 1 --no-deps \
          >/tmp/rust-hdl-cargo-metadata.json
        cargo-resume cargo test --workspace --no-run
        """
    ).strip()


def _dependency_epoch_guard(profile_name: str) -> str:
    """Normalize registry drift before any case-owned Cargo preparation.

    Case workers frequently provide a custom prepare script. Keep this small
    profile-level guard outside that script so lockless historical bases remain
    buildable even when the worker focuses on a single crate and omits the
    repository's known dependency pins.
    """
    return dedent(
        f"""
        if [[ ! -f Cargo.lock ]]; then
          echo "[rust_hdl {profile_name}] resolving lockless dependency epoch"
          if grep -R -q --include='Cargo.toml' \\
              -E '^[[:space:]]*toml[[:space:]]*=' .; then
            cargo-resume cargo update -p toml --precise 0.4.10
          else
            # Some early lockless snapshots do not use TOML at all. Generate
            # their lockfile so the URL epoch can still be inspected.
            cargo-resume cargo metadata --format-version 1 --no-deps \\
              >/tmp/rust-hdl-lockless-metadata.json
          fi
          if [[ -f Cargo.lock ]] && grep -A 2 '^name = "url"$' Cargo.lock | \\
              grep -q '^version = "2\\.'; then
            cargo-resume cargo update -p url --precise 2.4.1
          fi
        fi
        """
    ).strip()


class RustHdlImageBase(ImageBase):
    def dockerfile(self) -> str:
        toolchain = (
            LEGACY_TOOLCHAIN
            if self.profile.name == "legacy"
            else STABLE_TOOLCHAIN
        )
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(toolchain),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                _rust_bootstrap(toolchain),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone --no-tags https://github.com/{REPO}.git {WORKDIR}"
                ),
                "COPY cargo-resume /usr/local/bin/cargo-resume",
                "RUN chmod 0755 /usr/local/bin/cargo-resume",
                f"WORKDIR {WORKDIR}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [FileSpec("cargo-resume", _cargo_resume_helper() + "\n")]


class RustHdlImageDefault(ImageDefault):
    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-rust-hdl-cargo-home,target=/usr/local/cargo/registry \\
                --mount=type=cache,id=hwe-rust-hdl-cargo-git,target=/usr/local/cargo/git \\
                --mount=type=cache,id=hwe-rust-hdl-target,target={self.workdir}/target \\
                bash /home/prepare.sh && rm -f /home/prepare.sh

            WORKDIR {self.workdir}
            CMD ["/bin/bash"]
            """
        ).strip()

    def files(self) -> list[FileSpec]:
        setup_script = self.task.prepare_script.strip() or _profile_setup_script(
            self.task.base_commit, self.profile.name
        )
        checkout = dedent(
            f"""
            #!/usr/bin/env bash
            set -euo pipefail

            cd {self.workdir}
            git checkout --force {self.task.base_commit}
            """
        ).strip()
        snapshot = dedent(
            f"""
            cd {self.workdir}
            actual_commit="$(git rev-parse HEAD)"
            if [[ "$actual_commit" != "{self.task.base_commit}" ]]; then
              echo "prepare_script changed HEAD to $actual_commit" >&2
              exit 21
            fi

            rm -rf .git
            git init
            git config user.email setup@local.invalid
            git config user.name env-builder
            git add -A -- .
            git commit --quiet -m "source and preparation baseline snapshot"
            """
        ).strip()
        body = "\n\n".join(
            [
                checkout,
                _dependency_epoch_guard(self.profile.name),
                setup_script.rstrip(),
                snapshot,
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class RustHdlTemplate(RepoTemplate):
    repo = REPO
    language = "rust"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return RustHdlImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return RustHdlImageDefault(self.get_profile(profile_name), task)


template = RustHdlTemplate()
