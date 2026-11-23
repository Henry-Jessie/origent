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
    prepared_snapshot_stage,
)


REPO = "riscv-non-isa/riscv-arch-test"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
UV_VERSION = "0.11.14"
RISCV_GCC_VERSION = "15.2.0-1"
RISCV_GCC_ARCHIVE = (
    f"xpack-riscv-none-elf-gcc-{RISCV_GCC_VERSION}-linux-x64.tar.gz"
)
RISCV_GCC_SHA256 = (
    "aaaa8060c914851a3e5ee1ba82cc3d6f80972f90638a05c6e823a37557a33758"
)
SPIKE_COMMIT = "56fd48e786604770fac73a8873c80525c1f00eed"
SAIL_VERSION = "0.11"
SAIL_ARCHIVE = "sail-riscv-Linux-x86_64.tar.gz"
SAIL_SHA256 = (
    "245458e160cdedd42eace879562412e8c08caeaf7ada1fbda44d807da34173a8"
)
RUBY_VERSION = "3.4.9"
RUBY_ARCHIVE = f"ruby-{RUBY_VERSION}.tar.xz"
RUBY_SHA256 = (
    "4231c54072601a171faed1699f105985e9971c94cd382b78feb4eb44eec2dd1a"
)
BUNDLER_VERSION = "4.0.12"
RISCV_CONFIG_VERSION = "2.17.0"

PROFILES = {
    "legacy-py310": Profile(
        name="legacy-py310",
        image_name="hwe-riscv-arch-test-legacy:v1",
        base_image="ubuntu:22.04",
        workdir=WORKDIR,
    ),
    "act4-uv": Profile(
        name="act4-uv",
        image_name="hwe-riscv-arch-test-act4:v1",
        base_image="ubuntu:24.04",
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            VIRTUAL_ENV={WORKDIR}/.venv \\
            UV_PROJECT_ENVIRONMENT={WORKDIR}/.venv \\
            UV_CACHE_DIR=/opt/uv-cache \\
            BUNDLE_PATH=/opt/bundle \\
            PATH={WORKDIR}/.venv/bin:/opt/riscv/bin:/opt/spike/bin:/opt/sail/bin:/opt/ruby/bin:$PATH
        """
    ).strip()


def _riscv_toolchain_install() -> str:
    archive_url = (
        "https://github.com/xpack-dev-tools/riscv-none-elf-gcc-xpack/"
        f"releases/download/v{RISCV_GCC_VERSION}/{RISCV_GCC_ARCHIVE}"
    )
    return dedent(
        f"""
        RUN curl -fL --retry 5 {archive_url} -o /tmp/{RISCV_GCC_ARCHIVE} && \\
            echo "{RISCV_GCC_SHA256}  /tmp/{RISCV_GCC_ARCHIVE}" | sha256sum -c - && \\
            mkdir -p /opt/riscv && \\
            tar -xzf /tmp/{RISCV_GCC_ARCHIVE} -C /opt/riscv --strip-components=1 && \\
            for prefix in riscv32-unknown-elf riscv64-unknown-elf; do \\
              for tool in /opt/riscv/bin/riscv-none-elf-*; do \\
                ln -s "$tool" "/usr/local/bin/${{prefix}}-${{tool##*riscv-none-elf-}}"; \\
              done; \\
            done && \\
            rm -f /tmp/{RISCV_GCC_ARCHIVE}
        """
    ).strip()


def _clone_repository() -> str:
    return dedent(
        f"""
        RUN mkdir -p /workspace && \\
            git clone https://github.com/{REPO}.git {WORKDIR}
        """
    ).strip()


def _legacy_packages() -> str:
    return (
        "autoconf automake bash bc bison build-essential ca-certificates curl "
        "device-tree-compiler diffutils file findutils flex gawk git jq less "
        "libboost-regex-dev libboost-system-dev libexpat1-dev libglib2.0-dev "
        "libtool make patch pkg-config procps python3 python3-dev python3-pip "
        "python3-venv qemu-system-misc tar unzip wget xz-utils zip"
    )


def _act4_packages() -> str:
    return (
        _legacy_packages()
        + " libffi-dev libgdbm-dev libgmp-dev libncurses-dev libreadline-dev"
        " libssl-dev libyaml-dev zlib1g-dev"
    )


def _spike_install() -> str:
    return dedent(
        f"""
        RUN git clone https://github.com/riscv/riscv-isa-sim.git /tmp/riscv-isa-sim && \\
            git -C /tmp/riscv-isa-sim checkout {SPIKE_COMMIT} && \\
            mkdir /tmp/riscv-isa-sim/build && \\
            cd /tmp/riscv-isa-sim/build && \\
            ../configure --prefix=/opt/spike && \\
            make -j"$(nproc)" && \\
            make install && \\
            rm -rf /tmp/riscv-isa-sim
        """
    ).strip()


def _sail_install() -> str:
    archive_url = (
        "https://github.com/riscv/sail-riscv/releases/download/"
        f"{SAIL_VERSION}/{SAIL_ARCHIVE}"
    )
    return dedent(
        f"""
        RUN curl -fL --retry 5 {archive_url} -o /tmp/{SAIL_ARCHIVE} && \\
            echo "{SAIL_SHA256}  /tmp/{SAIL_ARCHIVE}" | sha256sum -c - && \\
            mkdir -p /opt/sail && \\
            tar -xzf /tmp/{SAIL_ARCHIVE} -C /opt/sail --strip-components=1 && \\
            rm -f /tmp/{SAIL_ARCHIVE}
        """
    ).strip()


def _ruby_install() -> str:
    archive_url = (
        f"https://cache.ruby-lang.org/pub/ruby/3.4/{RUBY_ARCHIVE}"
    )
    return dedent(
        f"""
        RUN curl -fL --retry 5 {archive_url} -o /tmp/{RUBY_ARCHIVE} && \\
            echo "{RUBY_SHA256}  /tmp/{RUBY_ARCHIVE}" | sha256sum -c - && \\
            tar -xJf /tmp/{RUBY_ARCHIVE} -C /tmp && \\
            cd /tmp/ruby-{RUBY_VERSION} && \\
            ./configure --prefix=/opt/ruby --disable-install-doc && \\
            make -j"$(nproc)" && \\
            make install && \\
            /opt/ruby/bin/gem install bundler --version {BUNDLER_VERSION} --no-document && \\
            rm -rf /tmp/{RUBY_ARCHIVE} /tmp/ruby-{RUBY_VERSION}
        """
    ).strip()


def _toolchain_probe(profile_name: str) -> str:
    commands = [
        "riscv-none-elf-gcc --version",
        "riscv32-unknown-elf-gcc --version",
        "riscv64-unknown-elf-gcc --version",
        "python3 --version",
        "uv --version",
    ]
    if profile_name == "act4-uv":
        commands.extend(
            [
                "test -x /opt/spike/bin/spike",
                "sail_riscv_sim --version",
                "ruby --version",
                "bundle --version",
            ]
        )
    separator = " && " + "\\\n" + "    "
    return "RUN " + separator.join(commands)


def _checkout_source_stage(profile_name: str, base_commit: str) -> str:
    submodule_stage = ""
    if profile_name == "act4-uv":
        submodule_stage = dedent(
            """
            if [[ -f .gitmodules ]] && \\
               git config -f .gitmodules --get-regexp '^submodule\\..*\\.path$' | \\
                 grep -qE '[[:space:]]external/riscv-unified-db$'; then
              git submodule sync -- external/riscv-unified-db
              git submodule update --init external/riscv-unified-db
            fi
            """
        ).strip()
    return "\n".join(
        part
        for part in [
            f"cd {WORKDIR}",
            f"git checkout --force {base_commit}",
            submodule_stage,
            "rm -rf .git",
            "git init",
            "git config user.email setup@local.invalid",
            "git config user.name env-builder",
            "git add -A -- .",
            'git commit -m "source baseline snapshot"',
        ]
        if part
    )


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-py310":
        return dedent(
            f"""
            echo "[riscv-arch-test] prepare legacy commit {base_commit}"
            riscv64-unknown-elf-gcc --version
            if [[ -f requirements.txt ]]; then
              uv venv --python 3.10 .venv
              uv pip install --python .venv/bin/python \
                -r requirements.txt riscof riscv-config=={RISCV_CONFIG_VERSION}
            fi
            if [[ -f Makefile ]]; then
              make help >/tmp/riscv-arch-test-make-help.txt
            fi
            """
        ).strip()
    return dedent(
        f"""
        echo "[riscv-arch-test] prepare ACT4 commit {base_commit}"
        uv sync --frozen
        if [[ -f framework/src/act/data/Gemfile ]]; then
          (
            cd framework/src/act/data
            bundle install
          )
        fi
        uv run python --version
        riscv64-unknown-elf-gcc --version
        sail_riscv_sim --version
        """
    ).strip()


class RiscvArchTestImageBase(ImageBase):

    def dockerfile(self) -> str:
        sections = [
            f"FROM ghcr.io/astral-sh/uv:{UV_VERSION} AS uv",
            f"FROM {self.base_image}",
            "ENV DEBIAN_FRONTEND=noninteractive",
            _runtime_env(),
            (
                "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                f"    apt-get install -y --no-install-recommends "
                f"{_act4_packages() if self.profile.name == 'act4-uv' else _legacy_packages()} && \\\n"
                "    rm -rf /var/lib/apt/lists/*"
            ),
            "COPY --from=uv /uv /uvx /usr/local/bin/",
            _riscv_toolchain_install(),
        ]
        if self.profile.name == "act4-uv":
            sections.extend([_spike_install(), _sail_install(), _ruby_install()])
        sections.extend(
            [
                _toolchain_probe(self.profile.name),
                _clone_repository(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )
        return "\n\n".join(sections)


class RiscvArchTestImageDefault(ImageDefault):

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
        prepare_script = self.task.prepare_script.strip()
        setup_script = prepare_script or _profile_setup_script(
            self.profile.name,
            self.task.base_commit,
        )
        body = "\n\n".join(
            [
                "#!/usr/bin/env bash\nset -euo pipefail",
                _checkout_source_stage(
                    self.profile.name,
                    self.task.base_commit,
                ),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class RiscvArchTestTemplate(RepoTemplate):
    repo = REPO
    language = "assembly"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return RiscvArchTestImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return RiscvArchTestImageDefault(self.get_profile(profile_name), task)


template = RiscvArchTestTemplate()
