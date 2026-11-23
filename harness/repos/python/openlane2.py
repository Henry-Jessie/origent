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


REPO = "efabless/openlane2"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "classic-openlane20-py311": Profile(
        name="classic-openlane20-py311",
        image_name="hwe-openlane2-classic-openlane20-py311:v1",
        base_image="ghcr.io/efabless/openlane2:2.0.0",
        workdir=WORKDIR,
    ),
    "modern-openlane22-py311": Profile(
        name="modern-openlane22-py311",
        image_name="hwe-openlane2-modern-openlane22-py311:v1",
        base_image="ghcr.io/efabless/openlane2:2.2.0",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1 \\
            PYTHONDONTWRITEBYTECODE=1 \\
            PYTHONPATH={WORKDIR} \\
            PATH=/opt/hwe-venv/bin:$PATH
        """
    ).strip()


def _python_test_environment(profile_name: str) -> str:
    # The base clone is the current repository tip while case preparation may
    # select any historical commit. Keep the small Python support set needed by
    # both the current probe and modern historical modules available in the
    # shared venv; historical package metadata is intentionally not resolved.
    profile_packages = "'rapidfuzz>=3,<4' 'yamlcore==0.0.2' 'semver>=3,<4'"
    # ioplace-parser 0.4.0 declares an older ANTLR runtime even though its
    # generated parser uses the modern serialized ATN representation.
    profile_followup = (
        "python -m pip install --no-deps 'ioplace-parser==0.4.0' "
        "'antlr4-python3-runtime==4.13.2'"
    )
    profile_followup_line = (
        f" && {chr(92)}\n            {profile_followup}" if profile_followup else ""
    )
    return dedent(
        f"""
        RUN python3 -m venv --system-site-packages /opt/hwe-venv && \\
            python -m pip install --upgrade \\
              'pip<26' 'setuptools<76' wheel 'poetry-core<3' \\
              pytest pytest-xdist pytest-cov 'pyfakefs>=5.2.3,<6' \\
              'pillow>=10,<11' 'immutabledict>=2,<3' {profile_packages}{profile_followup_line} && \\
            tkinter_ext="$(find /nix/store -path '*python3.11-tkinter*' \\
              -name '_tkinter*.so' -print -quit)" && \\
            test -n "$tkinter_ext" && \\
            cp -L "$tkinter_ext" /opt/hwe-venv/lib/python3.11/site-packages/ && \\
            printf '%s\\n' "$HWE_RUNTIME_PYTHONPATH" > \\
              /opt/hwe-venv/lib/python3.11/site-packages/openlane-runtime.pth && \\
            python -c 'import tkinter'
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            python --version && \\
            python -m pip --version && \\
            openlane --version && \\
            openroad -version && \\
            yosys -V && \\
            magic --version && \\
            klayout -v && \\
            verilator --version
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "classic-openlane20-py311":
        epoch_check = dedent(
            """
            test -f setup.py
            test -f requirements.txt
            test ! -f pyproject.toml
            """
        ).strip()
    else:
        epoch_check = dedent(
            """
            test -f pyproject.toml
            grep -q 'build-backend = "poetry.core.masonry.api"' pyproject.toml
            """
        ).strip()

    return "\n".join(
        [
            f'echo "[openlane2] prepare {profile_name} tree {base_commit}"',
            epoch_check,
            "",
            "python -m pip install --no-deps --no-build-isolation --editable .",
            "python - <<'PY'",
            "import openlane",
            'print("[openlane2] import:", openlane.__file__)',
            "PY",
            "python -m pytest --version",
            "openroad -version",
            "yosys -V",
        ]
    )


class OpenLane2ImageBase(ImageBase):

    def dockerfile(self) -> str:
        source_stage: list[str] = []
        if self.profile.name == "classic-openlane20-py311":
            # Git in the 2.0.0 runtime cannot use HTTPS with its OpenSSL layout.
            # Clone in the known-good 2.2.0 runtime and copy the full object store.
            source_stage = [
                "FROM ghcr.io/efabless/openlane2:2.2.0 AS source-checkout",
                "ENV GIT_LFS_SKIP_SMUDGE=1 GIT_TERMINAL_PROMPT=0",
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
            ]
            checkout_stage = f"COPY --from=source-checkout {self.workdir} {self.workdir}"
        else:
            checkout_stage = (
                "RUN mkdir -p /workspace && \\\n"
                f"    git clone https://github.com/{REPO}.git {self.workdir}"
            )

        return "\n\n".join(
            source_stage
            + [
                f"FROM {self.base_image}",
                f"LABEL io.hwe-bench.repo={REPO} io.hwe-bench.profile={self.profile.name}",
                "ENV HWE_RUNTIME_PYTHONPATH=$PYTHONPATH",
                f"ENV HWE_REPO={REPO} HWE_PROFILE={self.profile.name}",
                _runtime_env(),
                _python_test_environment(self.profile.name),
                _toolchain_probe(),
                checkout_stage,
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class OpenLane2ImageDefault(ImageDefault):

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


class OpenLane2Template(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return OpenLane2ImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return OpenLane2ImageDefault(self.get_profile(profile_name), task)


template = OpenLane2Template()
