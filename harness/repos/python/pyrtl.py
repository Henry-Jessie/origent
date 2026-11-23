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


REPO = "UCSBarchlab/PyRTL"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-py39-setuptools": Profile(
        name="legacy-py39-setuptools",
        image_name="hwe-pyrtl-legacy-py39:v1",
        base_image="python:3.9-bookworm",
        workdir=WORKDIR,
    ),
    "modern-py311-uv": Profile(
        name="modern-py311-uv",
        image_name="hwe-pyrtl-modern-py311:v1",
        base_image="python:3.11-bookworm",
        workdir=WORKDIR,
    ),
}


def _runtime_env(profile_name: str) -> str:
    value = dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1 \\
            SETUPTOOLS_SCM_PRETEND_VERSION=0.0
        """
    ).strip()
    if profile_name == "modern-py311-uv":
        value += (
            " "
            + "\\"
            + "\n    UV_PYTHON=3.11 "
            + "\\"
            + "\n    UV_PYTHON_DOWNLOADS=never"
        )
    return value


def _os_install() -> str:
    packages = (
        "git ca-certificates bash curl jq patch diffutils file findutils "
        "make gcc g++ clang pkg-config graphviz iverilog yosys procps less"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \\
            apt-get install -y --no-install-recommends {packages} && \\
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _python_install(profile_name: str) -> str:
    common = (
        "'pip<26' wheel 'setuptools<81' six pyparsing 'pytest<9' "
        "'pytest-cov<8' 'pytest-xdist<4' graphviz editables hatchling hatch-vcs"
    )
    if profile_name == "legacy-py39-setuptools":
        common += " 'nose==1.3.7'"
    else:
        common += " 'uv<1'"
    return f"RUN python -m pip install --upgrade {common}"


def _toolchain_probe(profile_name: str) -> str:
    commands = [
        "git --version",
        "python --version",
        "python -m pip --version",
        "gcc --version",
        "clang --version",
        "dot -V",
        "iverilog -V",
        "yosys -V",
    ]
    if profile_name == "modern-py311-uv":
        commands.append("uv --version")
    continuation = " && " + "\\" + "\n    "
    return "RUN " + continuation.join(commands)


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-py39-setuptools":
        return dedent(
            f"""
            echo "[pyrtl] prepare legacy/setuptools-compatible tree {base_commit}"
            test -d pyrtl
            test -d tests
            test ! -f uv.lock
            if test -f pyproject.toml; then
              python -m pip install --no-build-isolation -e .
            elif test -f setup.py; then
              python -m pip install --no-build-isolation -e .
            else
              echo "unsupported PyRTL packaging layout" >&2
              exit 1
            fi
            python - <<'PY'
            import pyrtl
            pyrtl.reset_working_block()
            counter = pyrtl.Register(3, name="counter")
            counter.next <<= counter + 1
            sim = pyrtl.Simulation()
            sim.step({{}})
            assert sim.inspect(counter) == 0
            print("[pyrtl] Python simulation probe passed")
            PY
            """
        ).strip()
    return dedent(
        f"""
        echo "[pyrtl] prepare modern uv tree {base_commit}"
        test -f pyproject.toml
        test -f uv.lock
        test -f justfile
        uv sync --frozen --python 3.11
        uv run --python 3.11 python - <<'PY'
        import pyrtl
        pyrtl.reset_working_block()
        counter = pyrtl.Register(3, name="counter")
        counter.next <<= counter + 1
        sim = pyrtl.Simulation()
        sim.step({{}})
        assert sim.inspect(counter) == 0
        print("[pyrtl] uv Python simulation probe passed")
        PY
        """
    ).strip()


class PyRTLImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(self.profile.name),
                _os_install(),
                _python_install(self.profile.name),
                _toolchain_probe(self.profile.name),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class PyRTLImageDefault(ImageDefault):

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


class PyRTLTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return PyRTLImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return PyRTLImageDefault(self.get_profile(profile_name), task)


template = PyRTLTemplate()
