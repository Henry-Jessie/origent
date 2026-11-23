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


REPO = "google/xls"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:22.04"
BAZELISK_VERSION = "1.29.0"
BAZELISK_SHA256 = "5a408715e932c0250d28bd84555f12edbf70117de42f9181691c736eacc4a992"
BAZEL_VERSIONS = ("3.2.0", "4.0.0", "5.2.0", "6.4.0", "6.5.0", "7.4.1", "7.7.1")
PROFILES = {
    "bazelisk-history": Profile(
        name="bazelisk-history",
        image_name="hwe-xls-bazelisk-history:v3",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils gawk "
        "build-essential gcc-11 g++-11 gfortran default-jdk "
        "python3 python3-dev python3-venv python3-pip python3-distutils "
        "python-is-python3 libtinfo5 libtinfo6 libxml2-dev "
        "liblapack-dev libblas-dev zlib1g-dev libzstd-dev "
        "libedit-dev libncurses-dev libffi-dev pkg-config "
        "cmake ninja-build bison flex swig procps less"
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

        version=$(awk '/^bazel [0-9]+\\.[0-9]+(\\.[0-9]+)?$/ {{print $2; exit}}' README.md)
        if [[ -z "$version" ]]; then
          version=7.4.1
        fi
        echo "[XLS] .bazelversion absent; using repository-compatible Bazel $version" >&2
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
            "    cmake --version && \\",
            "    ninja --version && \\",
            "    USE_BAZEL_VERSION=7.7.1 bazelisk --batch version",
        ]
    )


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[XLS] verify Bazel metadata at {base_commit}"
        bazel --batch version
        test -f WORKSPACE
        """
    ).strip()


class XlsImageBase(ImageBase):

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
                "COPY hwe-xls-bazel /usr/local/bin/hwe-xls-bazel",
                (
                    "RUN chmod 0755 /usr/local/bin/hwe-xls-bazel && \\\n"
                    "    ln -s /usr/local/bin/hwe-xls-bazel /usr/local/bin/bazel"
                ),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                (
                    "RUN useradd --create-home --uid 1000 --shell /bin/bash hwe && \\\n"
                    "    mkdir -p /opt/repoenv && \\\n"
                    "    chown hwe:hwe /home && \\\n"
                    f"    chown -R hwe:hwe {self.workdir} /opt/bazelisk /opt/repoenv"
                ),
                "ENV HOME=/home/hwe",
                "USER hwe",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [FileSpec("hwe-xls-bazel", _bazel_wrapper() + "\n")]


class XlsImageDefault(ImageDefault):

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


class XlsTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return XlsImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return XlsImageDefault(self.get_profile(profile_name), task)


template = XlsTemplate()
