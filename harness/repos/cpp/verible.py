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


REPO = "chipsalliance/verible"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BAZEL_VERSION_PATH = "/opt/repoenv/verible_bazel_version.txt"
BASE_IMAGE = "ubuntu:20.04"
BAZELISK_VERSION = "1.29.0"
BAZELISK_SHA256 = "5a408715e932c0250d28bd84555f12edbf70117de42f9181691c736eacc4a992"
BAZEL_VERSIONS = ("4.2.3", "6.5.0", "7.4.1", "7.6.0")
BAZEL_6_TRANSITION = "60cc641d"
PROFILES = {
    "bazelisk-history": Profile(
        name="bazelisk-history",
        image_name="hwe-verible-bazelisk-history:v4",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils gawk sed coreutils "
        "build-essential gcc-10 g++-10 default-jdk python3 python3-dev "
        "python3-venv python3-pip python3-distutils python-is-python3 "
        "cmake ninja-build bison flex m4 pkg-config zlib1g-dev procps less"
    )


def _runtime_env() -> str:
    return "\n".join(
        [
            "ENV GIT_LFS_SKIP_SMUDGE=1 \\",
            "    GIT_TERMINAL_PROMPT=0 \\",
            "    BAZELISK_HOME=/opt/bazelisk",
        ]
    )


def _install_bazelisk() -> str:
    versions = " ".join(BAZEL_VERSIONS)
    return "\n".join(
        [
            "RUN curl -fsSL \\",
            f"      https://github.com/bazelbuild/bazelisk/releases/download/v{BAZELISK_VERSION}/bazelisk-linux-amd64 \\",
            "      -o /usr/local/bin/bazelisk && \\",
            f'    echo "{BAZELISK_SHA256}  /usr/local/bin/bazelisk" | sha256sum -c - && \\',
            "    chmod 0755 /usr/local/bin/bazelisk && \\",
            "    mkdir -p /opt/bazelisk && \\",
            f"    for version in {versions}; do \\",
            '      USE_BAZEL_VERSION="$version" /usr/local/bin/bazelisk --batch version >/dev/null; \\',
            "    done",
        ]
    )


def _bazel_wrapper() -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        if [[ -s .bazelversion ]]; then
          exec /usr/local/bin/bazelisk "$@"
        fi

        version=""
        if [[ -s {BAZEL_VERSION_PATH} ]]; then
          version=$(<{BAZEL_VERSION_PATH})
        elif [[ -f MODULE.bazel ]]; then
          version=7.4.1
        else
          version=4.2.3
        fi
        echo "[Verible] using repository-compatible Bazel $version" >&2
        exec env USE_BAZEL_VERSION="$version" /usr/local/bin/bazelisk "$@"
        """
    ).strip()


def _toolchain_probe() -> str:
    return "\n".join(
        [
            "RUN git --version && \\",
            "    gcc --version && \\",
            "    g++ --version && \\",
            "    python3 --version && \\",
            "    java -version && \\",
            "    bison --version && \\",
            "    flex --version && \\",
            "    USE_BAZEL_VERSION=7.4.1 bazelisk --batch version",
        ]
    )


def _bazel_epoch_stage(base_commit: str) -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        git cat-file -e {base_commit}^{{commit}}
        if git cat-file -e {base_commit}:.bazelversion 2>/dev/null; then
          git show {base_commit}:.bazelversion > {BAZEL_VERSION_PATH}
        elif git cat-file -e {base_commit}:MODULE.bazel 2>/dev/null; then
          printf '%s\\n' 7.4.1 > {BAZEL_VERSION_PATH}
        elif git merge-base --is-ancestor {BAZEL_6_TRANSITION} {base_commit}; then
          printf '%s\\n' 6.5.0 > {BAZEL_VERSION_PATH}
        else
          printf '%s\\n' 4.2.3 > {BAZEL_VERSION_PATH}
        fi
        echo "[Verible] selected Bazel $(cat {BAZEL_VERSION_PATH}) for {base_commit}"
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[Verible] verify Bazel metadata at {base_commit}"
        test -f WORKSPACE -o -f MODULE.bazel
        bazel --batch version
        if [[ -d verible/common/strings ]]; then
          smoke_target=//verible/common/strings:position_test
        else
          smoke_target=//common/strings:position_test
        fi
        echo "[Verible] profile smoke target: $smoke_target"
        bazel --batch test --test_output=errors "$smoke_target"
        """
    ).strip()


class VeribleImageBase(ImageBase):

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
                _install_bazelisk(),
                (
                    "RUN update-alternatives --install /usr/bin/gcc gcc /usr/bin/gcc-10 100 && \\\n"
                    "    update-alternatives --install /usr/bin/g++ g++ /usr/bin/g++-10 100 && \\\n"
                    "    update-alternatives --install /usr/bin/cc cc /usr/bin/gcc-10 100 && \\\n"
                    "    update-alternatives --install /usr/bin/c++ c++ /usr/bin/g++-10 100"
                ),
                "COPY hwe-verible-bazel /usr/local/bin/hwe-verible-bazel",
                (
                    "RUN chmod 0755 /usr/local/bin/hwe-verible-bazel && \\\n"
                    "    ln -s /usr/local/bin/hwe-verible-bazel /usr/local/bin/bazel"
                ),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                (
                    "RUN useradd --create-home --uid 1000 --shell /bin/bash hwe && \\\n"
                    "    mkdir -p /opt/repoenv && \\\n"
                    f"    chown -R hwe:hwe {self.workdir} /opt/bazelisk /opt/repoenv"
                ),
                "ENV HOME=/home/hwe",
                "USER hwe",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [FileSpec("hwe-verible-bazel", _bazel_wrapper() + "\n")]


class VeribleImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            ENV GIT_DATE=1970-01-01 \\
                GIT_VERSION=hwe-bench \\
                COMMIT_TIMESTAMP=0

            COPY --chown=hwe:hwe prepare.sh /home/hwe/prepare.sh
            RUN bash /home/hwe/prepare.sh && rm -f /home/hwe/prepare.sh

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
                "#!/usr/bin/env bash\nset -euo pipefail\n\n"
                + _bazel_epoch_stage(self.task.base_commit),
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


class VeribleTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return VeribleImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return VeribleImageDefault(self.get_profile(profile_name), task)


template = VeribleTemplate()
