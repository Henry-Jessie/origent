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


REPO = "probe-rs/probe-rs"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
EARLY_TOOLCHAIN = "nightly-2020-12-31"
MID_TOOLCHAIN = "nightly-2022-12-31"
EXTRA_BASE_COMMITS = ("69191eb88eb76947509d3433d50002ed8dd922e2",)
PROFILES = {
    "rustup-history": Profile(
        name="rustup-history",
        image_name="hwe-probe-rs-rustup-history:v5",
        base_image="ubuntu:22.04",
        workdir=WORKDIR,
    ),
}


def _base_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch openssh-client "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "build-essential pkg-config cmake ninja-build clang llvm lld "
        "python3 python3-dev python3-venv python3-pip "
        "libudev-dev libusb-1.0-0-dev libftdi1-dev libhidapi-dev "
        "libssl-dev zlib1g-dev procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CARGO_HOME=/usr/local/cargo \
            RUSTUP_HOME=/usr/local/rustup \
            CARGO_NET_GIT_FETCH_WITH_CLI=true \
            CARGO_HTTP_TIMEOUT=600 \
            CARGO_TERM_COLOR=never \
            RUST_BACKTRACE=1 \
            PATH=/usr/local/cargo/bin:$PATH
        """
    ).strip()


def _rust_bootstrap() -> str:
    return dedent(
        f"""
        RUN curl -fsSL --retry 5 https://sh.rustup.rs -o /tmp/rustup-init.sh && \
            sh /tmp/rustup-init.sh -y --no-modify-path --profile minimal \
              --default-toolchain stable && \
            rm -f /tmp/rustup-init.sh

        RUN set -eux; \
            rustup set profile minimal; \
            rustup toolchain install {EARLY_TOOLCHAIN} --profile minimal; \
            rustup toolchain install {MID_TOOLCHAIN} --profile minimal; \
            ln -sf /usr/local/cargo/bin/rustup /usr/local/bin/rustup; \
            ln -sf /usr/local/cargo/bin/rustc /usr/local/bin/rustc; \
            ln -sf /usr/local/cargo/bin/cargo /usr/local/bin/cargo; \
            rustc --version; \
            cargo --version; \
            cargo +{EARLY_TOOLCHAIN} --version; \
            cargo +{MID_TOOLCHAIN} --version
        """
    ).strip()


def _clone_repository() -> str:
    refs = " ".join(EXTRA_BASE_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            cd {WORKDIR} && \
            for sha in {refs}; do \
              git fetch --no-tags origin "$sha"; \
              git update-ref "refs/hwe-selected/$sha" "$sha"; \
            done
        """
    ).strip()


def _prepare_helper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail

        cd /workspace/probe-rs
        if [[ ! -f rust-toolchain.toml && ! -f rust-toolchain ]]; then
          rustup override set stable
          export CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse
          python3 - <<'PY'
        from pathlib import Path
        import re

        for manifest in Path(".").rglob("Cargo.toml"):
            text = manifest.read_text()
            updated = re.sub(
                r'(cargo_toml\\s*=\\s*)"[^"]+"',
                r'\\1"1.0.0"',
                text,
            )
            updated = updated.replace('funty = "=1.1.0"', 'funty = "2.0.0"')
            updated = re.sub(
                r'jaylink\\s*=\\s*\\{[^\\n]*version\\s*=\\s*"([^"]+)"[^\\n]*\\}',
                r'jaylink = { version = "\\1", git = "https://github.com/jonas-schievink/jaylink", rev = "546331c3e8873630c1e73d9190c69dff5bec638f" }',
                updated,
            )
            updated = re.sub(
                r'cmsis-pack\\s*=\\s*\\{[^\\n]*version\\s*=\\s*"([^"]+)"[^\\n]*\\}',
                r'cmsis-pack = "\\1"',
                updated,
            )
            updated = re.sub(
                r'(cmsis-pack\\s*=\\s*)\\{\\s*git\\s*=\\s*"[^"]+"\\s*\\}',
                r'\\1"0.7.2"',
                updated,
            )
            if updated != text:
                manifest.write_text(updated)
        PY
          cargo-resume cargo generate-lockfile
        fi

        rustup show active-toolchain
        rustc --version
        cargo --version

        if [[ -f probe-rs/Cargo.toml ]]; then
          manifest=probe-rs/Cargo.toml
        elif [[ -f ocd/Cargo.toml ]]; then
          manifest=ocd/Cargo.toml
        else
          echo "[probe-rs] no supported library manifest" >&2
          exit 20
        fi

        cargo-resume cargo metadata --manifest-path "$manifest" --format-version 1 --no-deps \
          >/tmp/probe-rs-cargo-metadata.json
        cargo-resume cargo test --manifest-path "$manifest" --lib --no-run
        """
    ).strip()


def _cargo_resume() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -uo pipefail

        attempt=1
        while (( attempt <= 12 )); do
          "$@"
          rc=$?
          if [[ "$rc" -ne 143 ]]; then
            exit "$rc"
          fi
          echo "[cargo-resume] command received 143; continuing attempt $attempt/12" >&2
          attempt=$((attempt + 1))
        done
        exit 143
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        mkdir -p /opt/repoenv
        git show -s --format=%cs {base_commit} > /opt/repoenv/source_date.txt

        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -m "source baseline snapshot"
        """
    ).strip()


def _profile_prepare(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[probe-rs rustup-history] prepare {base_commit}"
        /usr/local/bin/hwe-probe-rs-prepare
        """
    ).strip()


class ProbeRSImageBase(ImageBase):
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
                _rust_bootstrap(),
                _clone_repository(),
                "COPY cargo-resume /usr/local/bin/cargo-resume",
                "COPY hwe-probe-rs-prepare /usr/local/bin/hwe-probe-rs-prepare",
                (
                    "RUN chmod 0755 /usr/local/bin/cargo-resume \\\n"
                    "    /usr/local/bin/hwe-probe-rs-prepare"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [
            FileSpec("cargo-resume", _cargo_resume() + "\n"),
            FileSpec("hwe-probe-rs-prepare", _prepare_helper() + "\n"),
        ]


class ProbeRSImageDefault(ImageDefault):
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
        setup = self.task.prepare_script.strip() or _profile_prepare(self.task.base_commit)
        body = "\n\n".join(
            [
                _checkout_source_script(self.task.base_commit),
                setup.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class ProbeRSTemplate(RepoTemplate):
    repo = REPO
    language = "rust"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return ProbeRSImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return ProbeRSImageDefault(self.get_profile(profile_name), task)


template = ProbeRSTemplate()
