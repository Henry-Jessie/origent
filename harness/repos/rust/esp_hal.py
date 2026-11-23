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


REPO = "esp-rs/esp-hal"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "rust:1.88-bookworm"
STABLE_TOOLCHAIN = "1.88.0"
HISTORICAL_NIGHTLY = "nightly-2024-06-12"
ESPUP_VERSION = "0.17.1"
ESPUP_SHA256 = "dbe54e9907b687809dbe1b955731569ed6df2b525362710d676256c5c8cf9ccd"
LEGACY_ESP_TOOLCHAIN = "1.67.0.0"
MODERN_ESP_TOOLCHAIN = "1.88.0.0"
MISSING_BASE_CARRIER = "45976924280bb1013aab264d937800c075df1119"
PROFILES = {
    "rustup-multitarget": Profile(
        name="rustup-multitarget",
        image_name="hwe-esp-hal-rustup-multitarget:v2",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch openssh-client "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils procps less "
        "build-essential pkg-config cmake ninja-build autoconf automake libtool "
        "python3 python3-venv python3-pip python3-yaml perl "
        "clang libclang-dev llvm-dev libssl-dev libudev-dev libusb-1.0-0-dev "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf"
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
            CARGO_HTTP_MULTIPLEXING=false \\
            CARGO_TERM_COLOR=never \\
            RUST_BACKTRACE=1 \\
            HWE_ESP_HAL_STABLE_TOOLCHAIN={STABLE_TOOLCHAIN} \\
            HWE_ESP_HAL_HISTORICAL_NIGHTLY={HISTORICAL_NIGHTLY} \\
            HWE_ESP_HAL_LEGACY_TOOLCHAIN=esp-legacy \\
            HWE_ESP_HAL_MODERN_TOOLCHAIN=esp \\
            ESPUP_EXPORT_FILE=/opt/esp/export-esp.sh \\
            ESPUP_LEGACY_EXPORT_FILE=/opt/esp/export-esp-legacy.sh \\
            PATH=/usr/local/cargo/bin:/usr/local/bin:$PATH
        """
    ).strip()


def _rust_bootstrap() -> str:
    return dedent(
        f"""
        RUN set -eux; \\
            rustup set profile minimal; \\
            rustup toolchain install {STABLE_TOOLCHAIN} --profile minimal \\
              --component rust-src --component rustfmt --component clippy \\
              --target riscv32imc-unknown-none-elf \\
              --target riscv32imac-unknown-none-elf \\
              --target riscv32imafc-unknown-none-elf; \\
            rustup toolchain install {HISTORICAL_NIGHTLY} --profile minimal \\
              --component rust-src --component rustfmt \\
              --target riscv32imc-unknown-none-elf \\
              --target riscv32imac-unknown-none-elf; \\
            rustup default {STABLE_TOOLCHAIN}; \\
            ln -sf /usr/local/cargo/bin/rustup /usr/local/bin/rustup; \\
            ln -sf /usr/local/cargo/bin/rustc /usr/local/bin/rustc; \\
            ln -sf /usr/local/cargo/bin/cargo /usr/local/bin/cargo; \\
            rustc --version; \\
            cargo --version; \\
            cargo +{HISTORICAL_NIGHTLY} --version
        """
    ).strip()


def _espup_bootstrap() -> str:
    installer = dedent(
        f"""
        RUN set -eux; \\
            curl -fL \\
              https://github.com/esp-rs/espup/releases/download/v{ESPUP_VERSION}/espup-x86_64-unknown-linux-gnu \\
              -o /usr/local/bin/espup; \\
            echo "{ESPUP_SHA256}  /usr/local/bin/espup" | sha256sum -c -; \\
            chmod 0755 /usr/local/bin/espup; \\
            mkdir -p /opt/esp
        """
    ).strip()
    modern = dedent(
        f"""
        RUN set -eux; \\
            espup install --name esp --toolchain-version {MODERN_ESP_TOOLCHAIN} \\
              --stable-version {STABLE_TOOLCHAIN} --targets all \\
              --export-file /opt/esp/export-esp.sh; \\
            test -s /opt/esp/export-esp.sh
        """
    ).strip()
    legacy = dedent(
        f"""
        RUN set -eux; \\
            espup install --name esp-legacy --toolchain-version {LEGACY_ESP_TOOLCHAIN} \\
              --stable-version {STABLE_TOOLCHAIN} --targets esp32,esp32s2,esp32s3 \\
              --export-file /opt/esp/export-esp-legacy.sh; \\
            test -s /opt/esp/export-esp-legacy.sh
        """
    ).strip()
    verify = dedent(
        """
        RUN set -eux; \\
            bash -lc 'source /opt/esp/export-esp.sh && cargo +esp --version && test -f "$(rustc +esp --print sysroot)/lib/rustlib/src/rust/library/core/Cargo.toml"'; \\
            bash -lc 'source /opt/esp/export-esp-legacy.sh && cargo +esp-legacy --version'
        """
    ).strip()
    return "\n\n".join([installer, modern, legacy, verify])


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[esp-hal rustup-multitarget] prepare {base_commit}"

        rustup override set "$HWE_ESP_HAL_STABLE_TOOLCHAIN"
        rustup show active-toolchain
        rustc --version
        cargo --version
        cargo +"$HWE_ESP_HAL_HISTORICAL_NIGHTLY" --version
        cargo +"$HWE_ESP_HAL_MODERN_TOOLCHAIN" --version
        cargo +"$HWE_ESP_HAL_LEGACY_TOOLCHAIN" --version

        if [[ -f esp-hal-procmacros/Cargo.toml ]]; then
          manifest=esp-hal-procmacros/Cargo.toml
          cargo-resume cargo +"$HWE_ESP_HAL_STABLE_TOOLCHAIN" metadata \\
            --manifest-path "$manifest" --format-version 1 --no-deps \\
            >/tmp/esp-hal-cargo-metadata.json
          cargo-resume cargo +"$HWE_ESP_HAL_STABLE_TOOLCHAIN" test \\
            --manifest-path "$manifest" --lib --no-run
        elif [[ -f esp-hal-common/Cargo.toml ]]; then
          manifest=esp-hal-common/Cargo.toml
          cargo-resume cargo +"$HWE_ESP_HAL_STABLE_TOOLCHAIN" metadata \\
            --manifest-path "$manifest" --format-version 1 --no-deps \\
            >/tmp/esp-hal-cargo-metadata.json
          cargo-resume cargo +"$HWE_ESP_HAL_STABLE_TOOLCHAIN" check \\
            --manifest-path "$manifest" --features esp32c3 \\
            --target riscv32imc-unknown-none-elf
        else
          echo "[esp-hal rustup-multitarget] no supported core manifest at {base_commit}" >&2
          exit 20
        fi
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


def _entrypoint_script() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail

        if [[ -f /opt/esp/export-esp.sh ]]; then
          # espup records only public toolchain paths here; no credentials or proxy endpoints.
          source /opt/esp/export-esp.sh
        fi

        exec "$@"
        """
    ).strip()


class EspHalImageBase(ImageBase):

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
                _espup_bootstrap(),
                (
                    "COPY cargo-resume /usr/local/bin/cargo-resume\n"
                    "COPY esp-entrypoint.sh /usr/local/bin/esp-entrypoint\n"
                    "RUN chmod 0755 /usr/local/bin/cargo-resume \\\n"
                    "    /usr/local/bin/esp-entrypoint && \\\n"
                    "    ln -sf /opt/esp/export-esp.sh /etc/profile.d/esp.sh"
                ),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} fetch --no-tags origin \\\n"
                    f"      {MISSING_BASE_CARRIER}:refs/hwe-selected/pr-486-carrier"
                ),
                f"WORKDIR {self.workdir}",
                'ENTRYPOINT ["/usr/local/bin/esp-entrypoint"]',
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [
            FileSpec("cargo-resume", _cargo_resume() + "\n"),
            FileSpec("esp-entrypoint.sh", _entrypoint_script() + "\n"),
        ]


class EspHalImageDefault(ImageDefault):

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
        prepare_script = self.task.prepare_script.strip()
        setup_script = prepare_script or _profile_setup_script(
            self.task.base_commit
        )
        body = "\n\n".join(
            [
                "#!/usr/bin/env bash\nset -euo pipefail",
                "source /opt/esp/export-esp.sh",
                checkout_source_stage(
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


class EspHalTemplate(RepoTemplate):
    repo = REPO
    language = "rust"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return EspHalImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return EspHalImageDefault(self.get_profile(profile_name), task)


template = EspHalTemplate()
