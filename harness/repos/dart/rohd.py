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


REPO = "intel/rohd"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-dart2": Profile(
        name="legacy-dart2",
        image_name="hwe-rohd-dart2:v1",
        base_image="dart:2.19.6",
        workdir=WORKDIR,
    ),
    "modern-dart3": Profile(
        name="modern-dart3",
        image_name="hwe-rohd-dart3:v1",
        base_image="dart:3.10.7",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc g++ pkg-config iverilog nodejs procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV DEBIAN_FRONTEND=noninteractive \
            GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            PUB_ENVIRONMENT=hwe-bench
        """
    ).strip()


def _os_install() -> str:
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \
            apt-get install -y --no-install-recommends {_base_os_packages()} && \
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            dart --version && \
            iverilog -V && \
            vvp -V && \
            node --version && \
            gcc --version
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    expected_sdk_major = "2" if profile_name == "legacy-dart2" else "3"
    return dedent(
        f"""
        echo "[rohd] prepare {profile_name} tree {base_commit}"
        test -f pubspec.yaml
        test -d lib
        test -d test
        dart --version 2>&1 | grep -Eq 'Dart SDK version: {expected_sdk_major}\\.'
        iverilog -V
        dart pub get
        dart test --help >/dev/null
        """
    ).strip()


class RohdImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                _runtime_env(),
                _os_install(),
                "RUN ln -sf /usr/lib/dart/bin/dart /usr/local/bin/dart",
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class RohdImageDefault(ImageDefault):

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


class RohdTemplate(RepoTemplate):
    repo = REPO
    language = "dart"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return RohdImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return RohdImageDefault(self.get_profile(profile_name), task)


template = RohdTemplate()
