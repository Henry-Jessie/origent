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


REPO = "veryl-lang/veryl"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
RUST192_WARM_COMMIT = "fd59a3090125498812214eefae23e611ae731551"
PROFILES = {
    "rust179-cargo3": Profile(
        name="rust179-cargo3",
        image_name="hwe-veryl-rust179-cargo3:v1",
        base_image="rust:1.79-bookworm",
        workdir=WORKDIR,
    ),
    "rust191-cargo4": Profile(
        name="rust191-cargo4",
        image_name="hwe-veryl-rust191-cargo4:v1",
        base_image="rust:1.91-bookworm",
        workdir=WORKDIR,
    ),
    "rust192-cargo4": Profile(
        name="rust192-cargo4",
        image_name="hwe-veryl-rust192-cargo4:v1",
        base_image="rust:1.92-bookworm",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch openssh-client "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "build-essential pkg-config cmake ninja-build autoconf automake libtool "
        "libssl-dev libudev-dev python3 python3-dev python3-venv python3-pip "
        "iverilog verilator procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            CARGO_HOME=/usr/local/cargo \
            RUSTUP_HOME=/usr/local/rustup \
            CARGO_NET_GIT_FETCH_WITH_CLI=true \
            CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse \
            CARGO_HTTP_TIMEOUT=600 \
            CARGO_TERM_COLOR=never \
            RUST_BACKTRACE=1 \
            PATH=/usr/local/cargo/bin:$PATH
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            rustc --version && \
            cargo --version && \
            python3 --version && \
            iverilog -V && \
            verilator --version
        """
    ).strip()


def _expected_lock_version(profile_name: str) -> str:
    if profile_name == "rust179-cargo3":
        return "3"
    if profile_name in {"rust191-cargo4", "rust192-cargo4"}:
        return "4"
    raise ValueError(f"unsupported Veryl profile: {profile_name}")


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    expected_lock = _expected_lock_version(profile_name)
    return dedent(
        f"""
        echo "[Veryl {profile_name}] prepare {base_commit}"

        rustc --version
        cargo --version
        python3 --version
        verilator --version

        lock_version="$(awk '/^version = [0-9]+$/ {{print $3; exit}}' Cargo.lock)"
        if [[ "$lock_version" != "{expected_lock}" ]]; then
          echo "profile {profile_name} expects Cargo.lock version {expected_lock}, got $lock_version" >&2
          exit 20
        fi

        cargo metadata --locked --format-version 1 --no-deps \
          >/tmp/veryl-cargo-metadata.json
        cargo-resume fetch --locked
        """
    ).strip()


def _profile_warmup(profile_name: str) -> str:
    if profile_name != "rust192-cargo4":
        return "RUN true"
    return dedent(
        f"""
        ENV ZSTD_SYS_USE_PKG_CONFIG=1 \\
            CARGO_INCREMENTAL=0 \\
            CARGO_PROFILE_DEV_DEBUG=0 \\
            CARGO_PROFILE_TEST_DEBUG=0

        RUN set -eux; \
            cd {WORKDIR}; \
            original=$(git rev-parse HEAD); \
            git checkout --force {RUST192_WARM_COMMIT}; \
            CARGO_RESUME_ATTEMPTS=30 cargo-resume fetch --locked; \
            git checkout --force "$original"
        """
    ).strip()


class VerylImageBase(ImageBase):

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
                (
                    "RUN ln -sf /usr/local/cargo/bin/rustc /usr/local/bin/rustc && \\\n"
                    "    ln -sf /usr/local/cargo/bin/cargo /usr/local/bin/cargo && \\\n"
                    "    ln -sf /usr/local/cargo/bin/rustup /usr/local/bin/rustup && \\\n"
                    "    ln -sf /usr/local/cargo/bin/rustfmt /usr/local/bin/rustfmt && \\\n"
                    "    ln -sf /usr/local/cargo/bin/cargo-clippy /usr/local/bin/cargo-clippy && \\\n"
                    "    ln -sf /usr/local/cargo/bin/clippy-driver /usr/local/bin/clippy-driver"
                ),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} config advice.detachedHead false"
                ),
                (
                    "RUN printf '%s\\n' "
                    "'#!/usr/bin/env bash' "
                    "'set -u' "
                    "'attempt=1' "
                    "'max_attempts=${CARGO_RESUME_ATTEMPTS:-12}' "
                    "'while (( attempt <= max_attempts )); do' "
                    "'  cargo \"$@\"' "
                    "'  rc=$?' "
                    "'  if (( rc != 143 )); then exit \"$rc\"; fi' "
                    "'  echo \"cargo terminated with 143; resuming ($attempt/$max_attempts)\" >&2' "
                    "'  attempt=$((attempt + 1))' "
                    "'done' "
                    "'exit 143' "
                    "> /usr/local/bin/cargo-resume && \\\n"
                    "    chmod +x /usr/local/bin/cargo-resume"
                ),
                _profile_warmup(self.profile.name),
                (
                    f'LABEL io.hwe-bench.repo="{REPO}" '
                    f'io.hwe-bench.profile="{self.profile.name}"'
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class VerylImageDefault(ImageDefault):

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


class VerylTemplate(RepoTemplate):
    repo = REPO
    language = "rust"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return VerylImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return VerylImageDefault(self.get_profile(profile_name), task)


template = VerylTemplate()
