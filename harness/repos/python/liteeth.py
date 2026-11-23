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


REPO = "enjoy-digital/liteeth"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"

# LiteEth has no dependency lockfile.  Candidates through late 2022 use LiteX's
# legacy SoC bus helpers; newer candidates use LiteXModule and current bus APIs.
# All selected bases still import the compatibility stream_sim module, so the
# modern pins stop at the fixed 2026.04 release, before its June 2026 removal.
LITEX_COMMIT = "8ae30928574e9b28e630473651d6b0e2b1cdcc77"
LITEICLINK_COMMIT = "7436cbb3081f53e15d0691406114070eaea28c19"

PROFILES = {
    "legacy-litex2022-py39": Profile(
        name="legacy-litex2022-py39",
        image_name="hwe-liteeth-legacy-litex2022-py39:v1",
        base_image="python:3.9-bookworm",
        workdir=WORKDIR,
    ),
    "modern-litex2026-py39": Profile(
        name="modern-litex2026-py39",
        image_name="hwe-liteeth-modern-litex2026-py39:v1",
        base_image="python:3.9-bookworm",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1
        """
    ).strip()


def _os_install() -> str:
    packages = (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc g++ pkg-config iverilog verilator yosys ripgrep procps less"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \\
            apt-get install -y --no-install-recommends {packages} && \\
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _python_install(profile_name: str) -> str:
    if profile_name == "legacy-litex2022-py39":
        dependency_specs = "'litex==2022.12' 'liteiclink==2022.12'"
    else:
        dependency_specs = (
            f"'git+https://github.com/enjoy-digital/litex.git@{LITEX_COMMIT}' "
            f"'git+https://github.com/enjoy-digital/liteiclink.git@{LITEICLINK_COMMIT}'"
        )
    return dedent(
        f"""
        RUN python -m pip install --no-cache-dir --upgrade \\
                'pip<26' 'setuptools<76' wheel && \\
            python -m pip install --no-cache-dir \\
                'migen==0.9.2' \\
                'pyyaml<7' \\
                'pytest<9' \\
                {dependency_specs}
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            python --version && \\
            python -m pip --version && \\
            gcc --version && \\
            iverilog -V && \\
            verilator --version && \\
            yosys -V && \\
            python -c "import liteiclink, litex, migen, pytest, yaml; print('LiteX Python dependencies: OK')"
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-litex2022-py39":
        epoch_probe = "test -z \"$(rg -l 'class .*\\(LiteXModule\\)' liteeth test || true)\""
    else:
        epoch_probe = "rg -q 'class .*\\(LiteXModule\\)' liteeth"
    return dedent(
        f"""
        echo "[liteeth] prepare Python/Migen/LiteX tree {base_commit}"
        test -f setup.py
        test -d liteeth
        test -d test
        {epoch_probe}
        rg -q 'litex.soc.interconnect.stream_sim' test
        python -c "import litex.soc.interconnect.stream_sim; print('stream_sim compatibility: OK')"
        python -m pip install --no-deps -e .
        python -c "import liteeth, litex, migen; print('LiteEth import: OK')"
        python -m unittest -v test.test_model.TestModel.test_mac
        """
    ).strip()


class LiteEthImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                _os_install(),
                _python_install(self.profile.name),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class LiteEthImageDefault(ImageDefault):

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


class LiteEthTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return LiteEthImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return LiteEthImageDefault(self.get_profile(profile_name), task)


template = LiteEthTemplate()
