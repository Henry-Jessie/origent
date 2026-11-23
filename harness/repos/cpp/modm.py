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
    prepared_orphan_snapshot_stage,
)


REPO = "modm-io/modm"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "legacy-gcc9": Profile(
        name="legacy-gcc9",
        image_name="hwe-modm-legacy-gcc9:v1",
        base_image="ubuntu:20.04",
        workdir=WORKDIR,
    ),
    "modern-gcc12": Profile(
        name="modern-gcc12",
        image_name="hwe-modm-modern-gcc12:v1",
        base_image="ubuntu:22.04",
        workdir=WORKDIR,
    ),
    "recent-gcc14": Profile(
        name="recent-gcc14",
        image_name="hwe-modm-recent-gcc14:v1",
        base_image="ubuntu:24.04",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make build-essential cmake ninja-build ccache pkg-config "
        "autoconf automake libtool libtool-bin bison flex gperf gawk "
        "doxygen graphviz clang clang-format "
        "libxml2-dev libxslt1-dev libffi-dev zlib1g-dev "
        "libusb-1.0-0-dev libboost-dev "
        "python3 python3-dev python3-venv python3-pip "
        "python3-setuptools python3-wheel "
        "binutils-arm-none-eabi gcc-arm-none-eabi "
        "libnewlib-arm-none-eabi libstdc++-arm-none-eabi-newlib "
        "binutils-avr gcc-avr avr-libc avrdude "
        "gdb-multiarch openocd qemu-system-arm "
        "strace valgrind procps less"
    )


def _profile_compiler_packages(profile_name: str) -> str:
    if profile_name == "legacy-gcc9":
        return "gcc-9 g++-9 gcc-10 g++-10"
    if profile_name == "modern-gcc12":
        return "gcc-10 g++-10 gcc-11 g++-11 gcc-12 g++-12"
    if profile_name == "recent-gcc14":
        return "gcc-11 g++-11 gcc-12 g++-12 gcc-13 g++-13 gcc-14 g++-14"
    raise KeyError(profile_name)


def _preferred_compiler(profile_name: str) -> str:
    return {
        "legacy-gcc9": "9",
        "modern-gcc12": "12",
        "recent-gcc14": "14",
    }[profile_name]


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LC_ALL=C.UTF-8 \
            LANG=C.UTF-8 \
            SCONSFLAGS=-j8 \
            PATH=/opt/modm-venv/bin:$PATH
        """
    ).strip()


def _supplemental_os_install(profile_name: str) -> str:
    if profile_name != "legacy-gcc9":
        return ""
    packages = (
        "libboost-system-dev libboost-thread-dev libzmq3-dev libzmqpp-dev"
    )
    return dedent(
        f"""
        RUN apt-get -o Acquire::Check-Date=false update && \
            apt-get install -y --no-install-recommends \
              {packages} && \
            rm -rf /var/lib/apt/lists/*
        """
    ).strip()


def _python_tools_install(profile_name: str) -> str:
    lbuild_version = "1.14.1" if profile_name == "legacy-gcc9" else "1.21.8"
    scons_version = "3.1.2" if profile_name == "legacy-gcc9" else "4.8.1"
    modm_package = "" if profile_name == "legacy-gcc9" else "modm==0.2.1"
    current = dedent(
        f"""
        RUN python3 -m venv /opt/modm-venv && \
            /opt/modm-venv/bin/python -m pip install --no-cache-dir \
              pip==24.3.1 setuptools==75.3.2 wheel==0.45.1 && \
            /opt/modm-venv/bin/python -m pip install --no-cache-dir \
              {modm_package} lbuild=={lbuild_version} SCons=={scons_version} \
              GitPython==3.1.44 Jinja2==3.1.6 lxml==5.3.0 \
              PyYAML==6.0.2 pyelftools==0.31 anytree==2.12.1
        """
    ).strip()
    if profile_name != "legacy-gcc9":
        return current
    legacy_2018 = dedent(
        """
        RUN python3 -m venv /opt/modm-2018-venv && \
            /opt/modm-2018-venv/bin/python -m pip install --no-cache-dir \
              pip==24.3.1 setuptools==75.3.2 wheel==0.45.1 && \
            /opt/modm-2018-venv/bin/python -m pip install --no-cache-dir \
              lbuild==1.4.0 SCons==3.1.2 GitPython==3.1.44 \
              Jinja2==3.1.6 lxml==5.3.0 PyYAML==6.0.2 \
              pyelftools==0.31 anytree==2.12.1
        """
    ).strip()
    return "\n\n".join([current, legacy_2018])


def _toolchain_probe(profile_name: str) -> str:
    compiler = _preferred_compiler(profile_name)
    return dedent(
        f"""
        RUN git --version && \
            gcc-{compiler} --version && \
            g++-{compiler} --version && \
            arm-none-eabi-g++ --version && \
            avr-g++ --version && \
            python3 --version && \
            lbuild --version && \
            scons --version && \
            cmake --version && \
            ninja --version
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[modm] prepare hosted unit tests at {base_commit}"
        test -f repo.lb
        test -f test/Makefile

        git submodule sync --recursive
        git submodule update --init --recursive --jobs 8
        test -d ext/modm-devices

        tool_path=/opt/modm-venv/bin
        if [[ -x /opt/modm-2018-venv/bin/lbuild ]] && \
           {{ ! grep -q '^min_lbuild_version' repo.lb || \
             grep -qE '^min_lbuild_version = "1\\.[0-4]\\.' repo.lb; }}; then
          tool_path=/opt/modm-2018-venv/bin
        fi
        echo "[modm] build tools: $($tool_path/lbuild --version), $($tool_path/scons --version | head -1)"

        if grep -q '^run-hosted-linux:' test/Makefile; then
          PATH="$tool_path:$PATH" make -C test run-hosted-linux
        elif grep -q '^test-hosted-linux:' test/Makefile; then
          PATH="$tool_path:$PATH" make -C test test-hosted-linux
        else
          echo "[modm] no hosted unit-test target at {base_commit}" >&2
          exit 20
        fi
        find build -type f -perm /111 -print -quit | grep -q .
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd {WORKDIR}
        git checkout --force {base_commit}
        git clean -ffdx
        git submodule foreach --recursive 'git reset --hard && git clean -ffdx' || true
        """
    ).strip()


def _snapshot_source_script() -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        # Keep the superproject and initialized submodule metadata intact.
        # Some historical fixes advance gitlinks, and the gold patch must be
        # able to select and check out those exact dependency commits.
        git config user.email setup@local.invalid
        git config user.name env-builder
        git config gc.auto 0
        git add -A -- .
        git commit --quiet --allow-empty -m "source baseline snapshot"
        """
    ).strip()


def _install_stage_git_wrapper_script() -> str:
    return dedent(
        """
        # The local executor applies gold patches with `git apply`. Gitlink
        # changes update dependency commits only when the index is updated. If
        # the staged patch actually changes a gitlink, synchronize submodule
        # worktrees to that index; ordinary patches must not fetch dependencies.
        cat >/usr/local/bin/git <<'EOF'
        #!/usr/bin/env bash
        set -euo pipefail

        if [[ "${1:-}" == "apply" ]]; then
          shift
          has_index=0
          check_only=0
          for argument in "$@"; do
            [[ "$argument" == "--index" ]] && has_index=1
            [[ "$argument" == "--check" ]] && check_only=1
          done

          apply_args=("$@")
          if [[ "$has_index" -eq 0 ]]; then
            apply_args=(--index "${apply_args[@]}")
          fi
          /usr/bin/git apply "${apply_args[@]}"

          if [[ "$check_only" -eq 0 ]] && \
             [[ -f .gitmodules ]] && \
             /usr/bin/git diff --cached --raw --no-renames | \
               awk '$1 == ":160000" || $2 == "160000" { found=1 } END { exit !found }'
          then
            /usr/bin/git submodule sync --recursive
            /usr/bin/git submodule update --init --recursive --jobs 8
          fi
          exit 0
        fi

        exec /usr/bin/git "$@"
        EOF
        chmod 0755 /usr/local/bin/git
        hash -r
        """
    ).strip()


class ModmImageBase(ImageBase):

    def dockerfile(self) -> str:
        compiler = _preferred_compiler(self.profile.name)
        packages = " ".join(
            [_base_os_packages(), _profile_compiler_packages(self.profile.name)]
        )
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {packages} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                (
                    f"RUN update-alternatives --install /usr/bin/gcc gcc /usr/bin/gcc-{compiler} 100 && \\\n"
                    f"    update-alternatives --install /usr/bin/g++ g++ /usr/bin/g++-{compiler} 100"
                ),
                _supplemental_os_install(self.profile.name),
                _python_tools_install(self.profile.name),
                _toolchain_probe(self.profile.name),
                (
                    'RUN git config --system --add url."https://github.com/".insteadOf '
                    '"git@github.com:" && \\\n'
                    '    git config --system --add url."https://github.com/".insteadOf '
                    '"ssh://git@github.com/"'
                ),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} config advice.detachedHead false"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class ModmImageDefault(ImageDefault):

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
                _checkout_source_script(self.task.base_commit),
                setup_script.rstrip(),
                prepared_orphan_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
                _install_stage_git_wrapper_script(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class ModmTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return ModmImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return ModmImageDefault(self.get_profile(profile_name), task)


template = ModmTemplate()
