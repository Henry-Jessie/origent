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


REPO = "pulp-platform/FlooNoC"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BENDER_VERSION = "0.32.1"
BENDER_SHA256 = "59a36723b056a06b266dc68d4ceedcd0aa17a1c096e8c2ea512af264ff6a13f6"
UV_VERSION = "0.8.22"
UV_SHA256 = "741ff1f5742c5a4a25d2f829e8395355e43f7a5ae2ebc6368e9ae2df0efb69cf"

# Two selected PR bases are fetchable by object ID but are not retained by a
# named branch in a normal clone. Keep them reachable in the repository image.
EXTRA_BASE_COMMITS = (
    "c8058fd5241b3a2124f4d4aae21b4fb558c7b6fd",
    "6b5cabc5ea6303ec4ca0715d996b1dece7d68640",
)

PROFILES = {
    "unified-py312-bender032": Profile(
        name="unified-py312-bender032",
        image_name="hwe-floonoc-py312-bender032:v1",
        base_image="ubuntu:24.04",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV DEBIAN_FRONTEND=noninteractive \\
            LANG=C.UTF-8 \\
            LC_ALL=C.UTF-8 \\
            GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONDONTWRITEBYTECODE=1 \\
            PYTHONUNBUFFERED=1 \\
            UV_CACHE_DIR=/opt/uv-cache \\
            UV_NO_PROGRESS=1 \\
            UV_PYTHON_PREFERENCE=only-system \\
            BENDER_DB_DIR=/opt/bender \\
            PATH={WORKDIR}/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
        """
    ).strip()


def _os_install() -> str:
    return dedent(
        """
        RUN apt-get -o Acquire::Check-Date=false update && \
            apt-get install -y --no-install-recommends \
              bash build-essential ca-certificates ccache clang cmake curl \
              diffutils file findutils git gzip iverilog jq less make ninja-build \
              patch perl pkg-config procps python3 python3-dev python3-pip \
              python3-venv python-is-python3 rsync tar time unzip verilator wget \
              xz-utils zip zlib1g-dev && \
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _install_tools() -> str:
    return dedent(
        f"""
        RUN curl -fsSL -o /tmp/bender.tar.xz \
              https://github.com/pulp-platform/bender/releases/download/v{BENDER_VERSION}/bender-x86_64-unknown-linux-gnu.tar.xz && \
            echo "{BENDER_SHA256}  /tmp/bender.tar.xz" | sha256sum -c - && \
            tar -xJf /tmp/bender.tar.xz -C /tmp && \
            install -m 0755 /tmp/bender-x86_64-unknown-linux-gnu/bender /usr/local/bin/bender && \
            rm -rf /tmp/bender.tar.xz /tmp/bender-x86_64-unknown-linux-gnu && \
            curl -fsSL -o /tmp/uv.tar.gz \
              https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz && \
            echo "{UV_SHA256}  /tmp/uv.tar.gz" | sha256sum -c - && \
            tar -xzf /tmp/uv.tar.gz -C /tmp && \
            install -m 0755 /tmp/uv-x86_64-unknown-linux-gnu/uv /usr/local/bin/uv && \
            install -m 0755 /tmp/uv-x86_64-unknown-linux-gnu/uvx /usr/local/bin/uvx && \
            rm -rf /tmp/uv.tar.gz /tmp/uv-x86_64-unknown-linux-gnu && \
            mkdir -p /opt/bender /opt/uv-cache /opt/repoenv
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            python3 --version && \
            python3 -m pip --version && \
            uv --version && \
            bender --version && \
            gcc --version && \
            g++ --version && \
            iverilog -V && \
            verilator --version
        """
    ).strip()


def _clone_repository() -> str:
    extra_commits = " ".join(EXTRA_BASE_COMMITS)
    object_checks = " && ".join(
        f"git cat-file -e {commit}^{{commit}}" for commit in EXTRA_BASE_COMMITS
    )
    return dedent(
        f"""
        RUN mkdir -p /workspace && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            cd {WORKDIR} && \
            git fetch --no-tags origin {extra_commits} && \
            git cat-file -e HEAD^{{commit}} && \
            {object_checks}
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[floonoc] prepare unified Python/Bender tree {base_commit}"
        test -f Bender.yml
        python3 -m venv .venv
        . .venv/bin/activate
        python -m pip install --upgrade pip setuptools wheel
        if test -f uv.lock; then
          UV_PROJECT_ENVIRONMENT="$PWD/.venv" uv sync --locked --python "$PWD/.venv/bin/python"
        elif test -f pyproject.toml; then
          python -m pip install -e .
        elif test -f requirements.txt; then
          python -m pip install -r requirements.txt
        fi
        bender checkout
        bender script flist -t rtl > /tmp/floonoc-rtl.f
        test -s /tmp/floonoc-rtl.f
        python --version
        bender --version
        """
    ).strip()


class FlooNoCImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                _runtime_env(),
                _os_install(),
                _install_tools(),
                _toolchain_probe(),
                _clone_repository(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class FlooNoCImageDefault(ImageDefault):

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


class FlooNoCTemplate(RepoTemplate):
    repo = REPO
    language = "systemverilog"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return FlooNoCImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return FlooNoCImageDefault(self.get_profile(profile_name), task)


template = FlooNoCTemplate()
