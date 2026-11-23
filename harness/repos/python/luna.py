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


REPO = "greatscottgadgets/luna"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-nmigen-py39": Profile(
        name="legacy-nmigen-py39",
        image_name="hwe-luna-nmigen-py39:v1",
        base_image="python:3.9-bookworm",
        workdir=WORKDIR,
    ),
    "amaranth04-py39": Profile(
        name="amaranth04-py39",
        image_name="hwe-luna-amaranth04-py39:v1",
        base_image="python:3.9-bookworm",
        workdir=WORKDIR,
    ),
    "amaranth05-py311": Profile(
        name="amaranth05-py311",
        image_name="hwe-luna-amaranth05-py311:v1",
        base_image="python:3.11-bookworm",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            PIP_DISABLE_PIP_VERSION_CHECK=1 \
            PIP_ROOT_USER_ACTION=ignore \
            PYTHONUNBUFFERED=1
        """
    ).strip()


def _os_install() -> str:
    packages = (
        "bash build-essential ca-certificates curl file findutils git iverilog "
        "libusb-1.0-0 libusb-1.0-0-dev make patch pkg-config procps yosys"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \
            apt-get install -y --no-install-recommends {packages} && \
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _python_tooling(profile_name: str) -> str:
    if profile_name in {"legacy-nmigen-py39", "amaranth04-py39"}:
        return dedent(
            """
            RUN python -m pip install --upgrade \
                  'pip<26' 'setuptools<76' wheel \
                  'poetry==1.8.5' 'tox<4'
            """
        ).strip()
    return dedent(
        """
        RUN python -m pip install --upgrade \
              'pip<26' 'setuptools<76' wheel
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            python --version && \
            python -m pip --version && \
            gcc --version && \
            iverilog -V && \
            yosys -V
        """
    ).strip()


def _legacy_nmigen_install() -> str:
    return dedent(
        """
        python -m pip install --no-cache-dir \
          'pip==23.3.2' 'setuptools==57.5.0' 'wheel==0.37.1' \
          'setuptools_scm==5.0.2' 'MarkupSafe==2.0.1'
        python -m pip install --no-cache-dir --no-build-isolation \
          'git+https://github.com/nmigen/nmigen.git@f7c2b9419f9de450be76a0e9cf681931295df65f' \
          'git+https://github.com/nmigen/nmigen-soc.git@ecfad4d9abacf903a525f0a252c38844eda0d2dd' \
          'git+https://github.com/nmigen/nmigen-boards.git@6bbd2dd89f78f38f11ec497e34d4cddf8aae88dc' \
          'git+https://github.com/usb-tools/python-usb-protocol.git@2f8c2a8dc5314c730a4a5e3d8c1ea96f82f30d16' \
          'apollo-fpga==0.0.3' libusb1 'MarkupSafe==2.0.1' \
          pyserial pyusb pyvcd
        python -m pip install --no-deps --no-build-isolation -e .
        """
    ).strip()


def _amaranth04_poetry_install() -> str:
    return dedent(
        """
        python -m pip install --no-cache-dir \
          'pip==23.3.2' 'setuptools==57.5.0' 'wheel==0.37.1' \
          'setuptools_scm==7.1.0'
        python -m pip install --no-cache-dir --no-build-isolation \
          'git+https://github.com/amaranth-lang/amaranth.git@af7c11441db7d733db2f4a34190867c11e59a7a0' \
          'git+https://github.com/amaranth-lang/amaranth-soc.git@217d4ea76ad3b3bbf146980d168bc7b3b9d95a18' \
          'git+https://github.com/amaranth-lang/amaranth-boards.git@2d0a23b75ebb769874719297dec65ff07ca9e79f' \
          'git+https://github.com/usb-tools/python-usb-protocol.git@a9830731a8de6946bfee014e6b0188ee83a716f2' \
          'apollo-fpga==0.0.5' libusb1 pyserial pyusb pyvcd
        python -m pip install --no-deps --no-build-isolation -e .
        """
    ).strip()


def _amaranth04_setuptools_install() -> str:
    return dedent(
        """
        python -m pip install --no-cache-dir \
          'pip==23.3.2' 'setuptools==57.5.0' 'wheel==0.37.1' \
          'setuptools_scm==7.1.0'
        python -m pip install --no-cache-dir --no-build-isolation \
          'amaranth==0.4.5' \
          'git+https://github.com/amaranth-lang/amaranth-boards.git@2d0a23b75ebb769874719297dec65ff07ca9e79f' \
          'git+https://github.com/usb-tools/python-usb-protocol.git@a9830731a8de6946bfee014e6b0188ee83a716f2' \
          'apollo-fpga==0.0.5' libusb1 pyserial pyusb pyvcd
        python -m pip install --upgrade \
          'pip<26' 'setuptools<76' wheel
        python -m pip install --no-cache-dir --no-deps -e .
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-nmigen-py39":
        return dedent(
            f"""
            echo "[luna] prepare nMigen/Poetry tree {base_commit}"
            test -f pyproject.toml
            test -f poetry.lock
            grep -qi 'nmigen' pyproject.toml
            {_legacy_nmigen_install()}
            python -c 'import nmigen; import luna'
            python -m luna.gateware.stream.generator
            """
        ).strip()

    if profile_name == "amaranth04-py39":
        return dedent(
            f"""
            echo "[luna] prepare Amaranth pre-0.5 tree {base_commit}"
            test -f pyproject.toml
            grep -qi 'amaranth' pyproject.toml
            if test -f poetry.lock; then
              {_amaranth04_poetry_install()}
            else
              {_amaranth04_setuptools_install()}
            fi
            python -c 'import amaranth; import luna'
            if test -d tests; then
              python -m unittest discover -t . -s tests -p 'test_stream_generator.py' -v
            else
              python -m luna.gateware.stream.generator
            fi
            """
        ).strip()

    return dedent(
        f"""
        echo "[luna] prepare Amaranth 0.5 tree {base_commit}"
        test -f pyproject.toml
        grep -q 'amaranth~=0.5' pyproject.toml
        python -m pip install --no-cache-dir -e .
        python -c 'import amaranth; import luna'
        python -m unittest discover -t . -s tests -p 'test_stream_generator.py' -v
        """
    ).strip()


class LunaImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                _os_install(),
                _python_tooling(self.profile.name),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class LunaImageDefault(ImageDefault):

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


class LunaTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return LunaImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return LunaImageDefault(self.get_profile(profile_name), task)


template = LunaTemplate()
