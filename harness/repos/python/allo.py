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


REPO = "cornell-zhang/allo"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
LEGACY_HCL_SHA = "c63176cef8950f56ebac04f69364b4e87e079bed"
LLVM18_PATCH_COMMIT = "902733eedf21c840932769f3a1c5a14d81106f05"
PROFILE_LLVM_SHA = {
    "legacy-llvm15-py310": "4ba6a9c9f65bbc8bd06e3652cb20fd4dfc846137",
    "hcl-llvm18-py38": "4706251a3186c34da0ee8fd894f7e6b095da8fdc",
    "hcl-llvm18-py312": "4706251a3186c34da0ee8fd894f7e6b095da8fdc",
    "integrated-llvm19-py312": "fbec1c2a08ce2ae9750ddf3cecc86c5dd2bbc9d8",
    "integrated-llvm21-pybind-py312": "1335a05ab8bc8339ce24be3a9da89d8c3f4e0571",
    "integrated-llvm21-nanobind-py312": "6b09f739c4d085dc39eb9ff220c786bc3aa8c7fb",
}
PROFILES = {
    "legacy-llvm15-py310": Profile(
        name="legacy-llvm15-py310",
        image_name="hwe-allo-legacy-llvm15-py310:v1",
        base_image="zzzdavid/llvm-project:15.0.0",
        workdir=WORKDIR,
    ),
    "hcl-llvm18-py38": Profile(
        name="hcl-llvm18-py38",
        image_name="hwe-allo-hcl-llvm18-py38:v1",
        base_image="chhzh123/llvm-project:18.x",
        workdir=WORKDIR,
    ),
    "hcl-llvm18-py312": Profile(
        name="hcl-llvm18-py312",
        image_name="hwe-allo-hcl-llvm18-py312:v1",
        base_image="chhzh123/llvm-project:18.x",
        workdir=WORKDIR,
    ),
    "integrated-llvm19-py312": Profile(
        name="integrated-llvm19-py312",
        image_name="hwe-allo-integrated-llvm19-py312:v1",
        base_image="chhzh123/allo:llvm-19.x-py3.12",
        workdir=WORKDIR,
    ),
    "integrated-llvm21-pybind-py312": Profile(
        name="integrated-llvm21-pybind-py312",
        image_name="hwe-allo-integrated-llvm21-pybind-py312:v1",
        base_image="chhzh123/allo:llvm-21.1.7x",
        workdir=WORKDIR,
    ),
    "integrated-llvm21-nanobind-py312": Profile(
        name="integrated-llvm21-nanobind-py312",
        image_name="hwe-allo-integrated-llvm21-nanobind-py312:v1",
        base_image="chhzh123/allo:latest",
        workdir=WORKDIR,
    ),
}


def _is_legacy(profile_name: str) -> bool:
    return profile_name == "legacy-llvm15-py310"


def _is_hcl(profile_name: str) -> bool:
    return profile_name in {
        "legacy-llvm15-py310",
        "hcl-llvm18-py38",
        "hcl-llvm18-py312",
    }


def _llvm_root(profile_name: str) -> str:
    if _is_legacy(profile_name):
        return "/home/circleci/llvm-project"
    return "/root/llvm-project"


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc g++ cmake ninja-build pkg-config ccache "
        "python3-dev libffi-dev libgomp1 procps less"
    )


def _runtime_env(profile_name: str) -> str:
    llvm_root = _llvm_root(profile_name)
    if profile_name == "legacy-llvm15-py310":
        python_path = f"/opt/hcl-dialect/build/tools/hcl/python_packages/hcl_core:{WORKDIR}"
        path_prefix = f"{llvm_root}/build/bin:/usr/local/bin"
    elif profile_name in {"hcl-llvm18-py38", "hcl-llvm18-py312"}:
        python_path = (
            f"{WORKDIR}/externals/hcl_mlir/build/tools/hcl/python_packages/hcl_core:"
            f"{WORKDIR}"
        )
        if profile_name.endswith("py38"):
            python_prefix = "/root/miniconda/envs/hcl-dev/bin"
        else:
            python_prefix = "/opt/allo-py312/bin"
        path_prefix = f"{python_prefix}:{llvm_root}/build/bin"
    else:
        python_path = WORKDIR
        path_prefix = f"/root/miniconda/envs/allo/bin:{llvm_root}/build/bin"
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            PIP_DISABLE_PIP_VERSION_CHECK=1 \
            PIP_ROOT_USER_ACTION=ignore \
            PYTHONUNBUFFERED=1 \
            NUM_THREADS=8 \
            OMP_NUM_THREADS=8 \
            LLVM_BUILD_DIR={llvm_root}/build \
            PATH={path_prefix}:$PATH \
            PYTHONPATH={python_path}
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


def _clone_repository(profile_name: str) -> str:
    required = " ".join(
        [
            "1d6690f11b065c6dc1e810ff37c01cb877c0886f",
            "091ff53d8a4794f3fb94be5e365eca2630302362",
            "cec32446c333fadd9a75735d1d7c91d0f6ba2314",
            "0ea0967f76e75bf5592ea210f300663cf0ccff74",
            "a69a0a229466e0d678fdd620571f41df81ce65e7",
            "76130c638ac6f39a51822c5d450499d28f50121e",
        ]
    )
    llvm_root = _llvm_root(profile_name)
    return dedent(
        f"""
        RUN mkdir -p /workspace && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            cd {WORKDIR} && \
            for sha in {required}; do git cat-file -e "$sha^{{commit}}"; done && \
            git config --global --add safe.directory {WORKDIR} && \
            git config --global --add safe.directory {llvm_root}
        """
    ).strip()


def _legacy_hcl_install() -> str:
    llvm_build = f"{_llvm_root('legacy-llvm15-py310')}/build"
    return dedent(
        f"""
        RUN git clone https://github.com/cornell-zhang/hcl-dialect.git /opt/hcl-dialect && \
            cd /opt/hcl-dialect && \
            git checkout --detach {LEGACY_HCL_SHA} && \
            cmake -S . -B build -G "Unix Makefiles" \
              -DMLIR_DIR={llvm_build}/lib/cmake/mlir \
              -DLLVM_EXTERNAL_LIT={llvm_build}/bin/llvm-lit \
              -DPYTHON_BINDING=ON \
              -DPython3_EXECUTABLE=/usr/local/bin/python3 && \
            cmake --build build -- -j8 && \
            python3 -m pip install -e \
              build/tools/hcl/python_packages/hcl_core
        """
    ).strip()


def _llvm18_patch() -> str:
    return dedent(
        f"""
        RUN git -C {WORKDIR} show \
              {LLVM18_PATCH_COMMIT}:externals/llvm_patch > /tmp/allo-llvm18.patch && \
            cd /root/llvm-project && \
            if git apply --reverse --check /tmp/allo-llvm18.patch; then \
              echo '[Allo] LLVM 18 Python binding patch already applied'; \
            else \
              git apply --check /tmp/allo-llvm18.patch; \
              git apply /tmp/allo-llvm18.patch; \
              cmake --build build -- -j8; \
            fi && \
            rm -f /tmp/allo-llvm18.patch
        """
    ).strip()


def _hcl_py312_env() -> str:
    return dedent(
        """
        RUN wget -q \
              https://github.com/conda-forge/miniforge/releases/download/24.11.0-0/Miniforge3-24.11.0-0-Linux-x86_64.sh \
              -O /tmp/miniforge.sh && \
            echo '5fa69e4294be07229a94a1c1e8073fbf63894c757c2136f98c87b48f9d458793  /tmp/miniforge.sh' | \
              sha256sum -c - && \
            bash /tmp/miniforge.sh -b -p /opt/allo-py312 && \
            rm -f /tmp/miniforge.sh && \
            /opt/allo-py312/bin/python -m pip install --upgrade \
              'pip<26' setuptools wheel 'numpy<2' \
              'pybind11>=2.10,<2.11' cmake ninja
        """
    ).strip()


def _toolchain_probe(profile_name: str) -> str:
    llvm_root = _llvm_root(profile_name)
    expected = PROFILE_LLVM_SHA[profile_name]
    extra = ""
    if profile_name == "legacy-llvm15-py310":
        extra = " && python3 -c 'import hcl_mlir'"
    elif profile_name == "hcl-llvm18-py38":
        extra = " && test \"$(python --version 2>&1)\" = 'Python 3.8.17'"
    elif profile_name == "hcl-llvm18-py312":
        extra = (
            " && python -c 'import sys; "
            "assert sys.version_info[:2] == (3, 12)'"
        )
    elif profile_name == "integrated-llvm21-nanobind-py312":
        extra = " && python -c 'import nanobind'"
    else:
        extra = " && python -c 'import pybind11'"
    return dedent(
        f"""
        RUN git --version && \
            python --version && \
            gcc --version && \
            cmake --version && \
            ninja --version && \
            {llvm_root}/build/bin/llvm-config --version && \
            test "$(git -C {llvm_root} rev-parse HEAD)" = "{expected}"{extra}
        """
    ).strip()


def _checkout_source_script(profile_name: str, base_commit: str) -> str:
    expected_llvm = PROFILE_LLVM_SHA[profile_name]
    hcl_checkout = ""
    llvm_check = ""
    excludes = ["/mlir/build/", "/allo.egg-info/", "/build/"]
    if profile_name in {"hcl-llvm18-py38", "hcl-llvm18-py312"}:
        hcl_checkout = dedent(
            """
            git submodule update --init externals/hcl_mlir
            rm -f externals/hcl_mlir/.git
            """
        ).strip()
        excludes.append("/externals/hcl_mlir/")
    elif not _is_hcl(profile_name):
        llvm_check = dedent(
            f"""
            llvm_sha=$(git ls-tree HEAD externals/llvm-project | awk '$2 == "commit" {{print $3}}')
            test "$llvm_sha" = "{expected_llvm}"
            """
        ).strip()
    exclude_lines = "".join(f"{item}\\n" for item in excludes)
    parts = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        f"cd {WORKDIR}",
        f"git checkout --force {base_commit}",
    ]
    if llvm_check:
        parts.append(llvm_check)
    if hcl_checkout:
        parts.append(hcl_checkout)
    parts.extend(
        [
            "rm -rf .git",
            "git init",
            "git config user.email setup@local.invalid",
            "git config user.name env-builder",
            f"printf '{exclude_lines}' > .git/info/exclude",
            "git add -A -- .",
            'git commit -m "source baseline snapshot"',
        ]
    )
    return "\n".join(parts)


def _legacy_profile_setup(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[Allo] prepare LLVM 15 external-HCL baseline {base_commit}"
        test ! -e .gitmodules
        python -m pip install --upgrade 'pip<25' 'setuptools<70' wheel
        python -m pip install -r requirements.txt
        python -m pip install --no-deps -e .
        python -c 'import allo; import hcl_mlir'
        python -m pytest --collect-only -q tests/test_parser.py
        """
    ).strip()


def _hcl18_profile_setup(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[Allo] prepare LLVM 18 HCL-gitlink baseline {base_commit}"
        test -f externals/hcl_mlir/CMakeLists.txt
        rm -rf externals/hcl_mlir/build
        cmake -S externals/hcl_mlir -B externals/hcl_mlir/build \
          -G "Unix Makefiles" \
          -DMLIR_DIR="$LLVM_BUILD_DIR/lib/cmake/mlir" \
          -DLLVM_EXTERNAL_LIT="$LLVM_BUILD_DIR/bin/llvm-lit" \
          -DPYTHON_BINDING=ON \
          -DPython3_EXECUTABLE="$(command -v python)" \
          -DCMAKE_CXX_FLAGS="-Wfatal-errors -std=c++17"
        cmake --build externals/hcl_mlir/build -- -j8
        python -m pip install -e \
          externals/hcl_mlir/build/tools/hcl/python_packages/hcl_core
        python -m pip install --upgrade 'pip<25' 'setuptools<70' wheel
        python -m pip install -r requirements.txt
        python -m pip install --ignore-requires-python --no-deps -e .
        python -c 'import allo; import hcl_mlir'
        if [[ -f tests/test_parser.py ]]; then
          python -m pytest --collect-only -q tests/test_parser.py
        else
          python -m pytest --collect-only -q tests/test_builder.py
        fi
        """
    ).strip()


def _integrated_profile_setup(profile_name: str, base_commit: str) -> str:
    binding = "nanobind" if "nanobind" in profile_name else "pybind11"
    return dedent(
        f"""
        echo "[Allo] prepare integrated MLIR baseline {base_commit} with {binding}"
        test -f mlir/CMakeLists.txt
        test -d "$LLVM_BUILD_DIR/lib/cmake/mlir"
        rm -rf mlir/build
        python -m pip install --upgrade 'pip<26' setuptools wheel
        python -m pip install -r requirements.txt
        python -m pip install --no-build-isolation -e .
        python -c 'import allo; import allo._mlir.ir'
        python -m pytest --collect-only -q tests/test_builder.py
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-llvm15-py310":
        return _legacy_profile_setup(base_commit)
    if profile_name in {"hcl-llvm18-py38", "hcl-llvm18-py312"}:
        return _hcl18_profile_setup(base_commit)
    return _integrated_profile_setup(profile_name, base_commit)


def _prepared_snapshot_script() -> str:
    return dedent(
        f"""
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        cd {WORKDIR}
        git add -A -- .
        git commit --allow-empty -m "prepared baseline snapshot"
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class AlloImageBase(ImageBase):

    def dockerfile(self) -> str:
        sections = [
            f"FROM {self.base_image}",
            "USER root",
            'SHELL ["/bin/bash", "-o", "pipefail", "-c"]',
            "ENV DEBIAN_FRONTEND=noninteractive",
            _runtime_env(self.profile.name),
            _os_install(),
            _clone_repository(self.profile.name),
        ]
        if self.profile.name == "legacy-llvm15-py310":
            sections.append(_legacy_hcl_install())
        elif self.profile.name in {"hcl-llvm18-py38", "hcl-llvm18-py312"}:
            sections.append(_llvm18_patch())
            if self.profile.name == "hcl-llvm18-py312":
                sections.append(_hcl_py312_env())
        sections.extend(
            [
                _toolchain_probe(self.profile.name),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )
        return "\n\n".join(sections)


class AlloImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        cache_id = self.profile.name.replace("_", "-")
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-allo-{cache_id}-pip,target=/root/.cache/pip \
                bash /home/prepare.sh && rm -f /home/prepare.sh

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
                _checkout_source_script(self.profile.name, self.task.base_commit),
                setup_script.rstrip(),
                _prepared_snapshot_script(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class AlloTemplate(RepoTemplate):
    repo = REPO
    language = "python"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return AlloImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return AlloImageDefault(self.get_profile(profile_name), task)


template = AlloTemplate()
