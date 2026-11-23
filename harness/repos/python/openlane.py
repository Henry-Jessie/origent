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
)


REPO = "The-OpenROAD-Project/OpenLane"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"

# The selected rows cover OpenLane's CentOS-7/Python-3.6 era (2020--2023).
# OpenDB's Python API changed at the December 2021 OpenROAD update, so retain a
# legacy image for pre-update rows and the maintained superstable image for the
# later tool epoch. Commit-specific setup remains case-owned.
PROFILES = {
    "legacy-2021-openlane": Profile(
        name="legacy-2021-openlane",
        image_name="hwe-openlane-legacy-2021:v1",
        base_image="efabless/openlane:2021.09.30_02.12.16",
        workdir=WORKDIR,
    ),
    "centos7-openlane-eda": Profile(
        name="centos7-openlane-eda",
        image_name="hwe-openlane-centos7-eda:v1",
        base_image="efabless/openlane:superstable",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PYTHONUNBUFFERED=1 \\
            PYTHONDONTWRITEBYTECODE=1 \\
            OPENLANE_ROOT={WORKDIR} \\
            OPENROAD_BIN=openroad \\
            TCL8_5_TM_PATH={WORKDIR}/scripts \\
            PYTHONPATH={WORKDIR} \\
            PATH={WORKDIR}:{WORKDIR}/scripts:/openlane:/openlane/scripts:/build//bin:/build//bin/Linux-x86_64:/build//pdn/scripts:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
        """
    ).strip()


def _toolchain_probe(profile_name: str) -> str:
    verilator_probe = (
        " && \\\n            verilator --version"
        if profile_name != "legacy-2021-openlane"
        else ""
    )
    return dedent(
        f"""
        RUN git --version && \\
            python3 --version && \\
            tclsh <<< 'puts [info patchlevel]' && \\
            openroad -version && \\
            sta -version && \\
            yosys -V{verilator_probe} && \\
            magic --version
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    return dedent(
        f"""
        echo "[openlane] prepare {profile_name} tree {base_commit}"
        test -f flow.tcl
        test -d scripts
        test -d designs
        # Historical rows intentionally use the runtime already shipped by the
        # OpenLane image.  Only verify the small Python/Tcl support surface; a
        # case-owned prepare_script may install extra case-specific packages.
        python3 - <<'PY'
        import click
        import yaml
        print("[openlane] Python support imports available")
        PY
        tclsh <<< 'puts "[openlane] Tcl [info patchlevel]"'
        openroad -version
        yosys -V
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    # Preserve the full object store until case-owned preparation finishes so a
    # case can initialize a submodule declared by its selected commit.
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        git clean -ffdqx
        """
    ).strip()


def _prepared_snapshot_script() -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        find . -mindepth 2 -name .git -exec rm -rf {{}} +
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git add -A -- .
        git commit -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class OpenLaneImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "LABEL io.hwe-bench.repo=The-OpenROAD-Project/OpenLane "
                f"io.hwe-bench.profile={self.profile.name}",
                _runtime_env(),
                _toolchain_probe(self.profile.name),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone --no-checkout https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    cd {self.workdir} && git checkout --force \"$(git symbolic-ref --short HEAD)\""
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class OpenLaneImageDefault(ImageDefault):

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
                _checkout_source_script(self.task.base_commit),
                setup_script.rstrip(),
                _prepared_snapshot_script(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class OpenLaneTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return OpenLaneImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return OpenLaneImageDefault(self.get_profile(profile_name), task)


template = OpenLaneTemplate()
