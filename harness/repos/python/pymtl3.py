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


REPO = "pymtl/pymtl3"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BRANCH_ONLY_BASE_COMMITS = (
    "b13fe7b3c7c9f171b9535a9eb3b87d1a52e1fccd",
    "3281937d968873aebf44ffbcd0c63ea75c03d4e1",
)
PROFILES = {
    "legacy-py27-v4008": Profile(
        name="legacy-py27-v4008",
        image_name="hwe-pymtl3-py27-v4008:v2",
        base_image="python:2.7-buster",
        workdir=WORKDIR,
    ),
    "classic-py37-v4036": Profile(
        name="classic-py37-v4036",
        image_name="hwe-pymtl3-py37-v4036:v2",
        base_image="python:3.7-bullseye",
        workdir=WORKDIR,
    ),
    "parallel-py38-v4228": Profile(
        name="parallel-py38-v4228",
        image_name="hwe-pymtl3-py38-v4228:v2",
        base_image="python:3.8-bookworm",
        workdir=WORKDIR,
    ),
    "assert-py38-v5016": Profile(
        name="assert-py38-v5016",
        image_name="hwe-pymtl3-py38-v5016:v2",
        base_image="python:3.8-bookworm",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip "
        "zip tar gzip bzip2 file findutils procps less make gcc g++ pkg-config "
        "libffi-dev graphviz iverilog yosys"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            PIP_DISABLE_PIP_VERSION_CHECK=1 \
            PIP_ROOT_USER_ACTION=ignore \
            PYTHONUNBUFFERED=1 \
            VERILATOR_ROOT=/opt/verilator \
            PYMTL_VERILATOR_INCLUDE_DIR=/opt/verilator/share/verilator/include \
            PATH=/opt/verilator/bin:$PATH
        """
    ).strip()


def _os_install(profile_name: str) -> str:
    packages = _base_os_packages()
    if profile_name == "legacy-py27-v4008":
        return dedent(
            f"""
            RUN sed -i \
                  -e 's|^deb http://deb.debian.org/debian buster|# deb http://deb.debian.org/debian buster|' \
                  -e 's|^deb http://security.debian.org/debian-security buster/updates|# deb http://security.debian.org/debian-security buster/updates|' \
                  -e 's|^# deb http://snapshot.debian.org/archive/debian/20200414T000000Z buster|deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20200414T000000Z buster|' \
                  -e 's|^# deb http://snapshot.debian.org/archive/debian-security/20200414T000000Z buster/updates|deb [check-valid-until=no] http://snapshot.debian.org/archive/debian-security/20200414T000000Z buster/updates|' \
                  -e 's|^# deb http://snapshot.debian.org/archive/debian/20200414T000000Z buster-updates|deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20200414T000000Z buster-updates|' \
                  /etc/apt/sources.list && \
                apt-get -o Acquire::Check-Valid-Until=false update && \
                apt-get install -y --no-install-recommends {packages} && \
                rm -rf /var/lib/apt/lists/*
            """
        ).strip()
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \
            apt-get install -y --no-install-recommends {packages} && \
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _verilator_version(profile_name: str) -> str:
    return {
        "legacy-py27-v4008": "4.008",
        "classic-py37-v4036": "4.036",
        "parallel-py38-v4228": "4.228",
        "assert-py38-v5016": "5.016",
    }[profile_name]


def _verilator_install(profile_name: str) -> str:
    version = _verilator_version(profile_name)
    archive = (
        f"verilator-github-actions-{version}.tar.gz"
        if version == "5.016"
        else f"verilator-travis-{version}.tar.gz"
    )
    return dedent(
        f"""
        RUN wget -q https://github.com/pymtl/verilator-travisci-cache/raw/master/{archive} \
              -O /tmp/verilator.tar.gz && \
            tar --no-same-owner -C /opt -xzf /tmp/verilator.tar.gz && \
            rm -f /tmp/verilator.tar.gz && \
            test -x /opt/verilator/bin/verilator && \
            test -d /opt/verilator/share/verilator/include && \
            if [ ! -e /opt/verilator/include ]; then \
              ln -s /opt/verilator/share/verilator/include /opt/verilator/include; \
            fi && \
            ln -sf /opt/verilator/bin/verilator /usr/local/bin/verilator && \
            ln -sf /opt/verilator/bin/verilator_bin /usr/local/bin/verilator_bin && \
            ln -sf /opt/verilator/bin/verilator_coverage /usr/local/bin/verilator_coverage
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            python --version && \
            python-config --includes && \
            gcc --version && \
            g++ --version && \
            iverilog -V && \
            yosys -V && \
            verilator --version
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-py27-v4008":
        return dedent(
            f"""
            echo "[pymtl3] prepare Python 2.7 / Verilator 4.008 tree {base_commit}"
            test -f setup.py
            test -d pymtl -o -d pymtl3
            python -m pip install --upgrade \
              'pip<21' 'setuptools<45' 'wheel<0.38'
            python -m pip install \
              'pytest>=4.4,<5' 'hypothesis>=4.18,<5' 'pytest-xdist<2' \
              'cffi<1.16' 'greenlet<1' 'pyparsing<3' 'graphviz<0.17' 'attrs<20'
            python -m pip install --no-deps -e .
            python -m pytest --version
            """
        ).strip()
    if profile_name == "classic-py37-v4036":
        return dedent(
            f"""
            echo "[pymtl3] prepare Python 3.7 / Verilator 4.036 tree {base_commit}"
            test -f setup.py
            test -d pymtl3
            python -m pip install --upgrade \
              'pip<24.1' 'setuptools<69' 'wheel<0.43'
            python -m pip install \
              'pytest>=6.2,<8' 'hypothesis>=5,<6.80' 'pytest-xdist<3' \
              'pytest-cov<5' 'cffi<2' 'greenlet<3' 'py<2' 'attrs<24' \
              'fasteners<1' graphviz
            python -m pip install --no-deps -e .
            python -m pytest --version
            """
        ).strip()
    return dedent(
        f"""
        echo "[pymtl3] prepare Python 3.8 / Verilator {_verilator_version(profile_name)} tree {base_commit}"
        test -f setup.py
        test -d pymtl3
        python -m pip install --upgrade \
          'pip<25' 'setuptools<70' 'wheel<0.46'
        python -m pip install \
          'pytest>=6.2,<8' 'hypothesis>=5,<6.100' 'pytest-xdist<3' \
          'pytest-cov<5' 'cffi<2' 'greenlet<3' 'py<2' 'attrs<24' \
          'fasteners<1' graphviz
        python -m pip install --no-deps -e .
        python -m pytest --version
        """
    ).strip()


class Pymtl3ImageBase(ImageBase):

    def dockerfile(self) -> str:
        branch_only = " ".join(BRANCH_ONLY_BASE_COMMITS)
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                _os_install(self.profile.name),
                _verilator_install(self.profile.name),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    cd {self.workdir} && \\\n"
                    f"    git fetch --no-tags origin {branch_only} && \\\n"
                    "    git cat-file -e b13fe7b3c7c9f171b9535a9eb3b87d1a52e1fccd^{commit} && \\\n"
                    "    git cat-file -e 3281937d968873aebf44ffbcd0c63ea75c03d4e1^{commit}"
                ),
                "ENV COLUMNS=120 LINES=40",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class Pymtl3ImageDefault(ImageDefault):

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


class Pymtl3Template(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return Pymtl3ImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return Pymtl3ImageDefault(self.get_profile(profile_name), task)


template = Pymtl3Template()
