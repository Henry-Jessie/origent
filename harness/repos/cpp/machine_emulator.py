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


REPO = "cartesi/machine-emulator"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PR_ONLY_HISTORY_REF = "refs/pull/111/head"

PROFILES = {
    "legacy-grpc-cxx17": Profile(
        name="legacy-grpc-cxx17",
        image_name="hwe-machine-emulator-legacy-grpc-cxx17:v1",
        base_image="cartesi/toolchain:0.16.0-rv64ima-lp64",
        workdir=WORKDIR,
    ),
    "bookworm-cxx17": Profile(
        name="bookworm-cxx17",
        image_name="hwe-machine-emulator-bookworm-cxx17:v1",
        base_image="cartesi/toolchain:0.17.0-rv64ima-lp64",
        workdir=WORKDIR,
    ),
    "bookworm-gcc12-cxx20": Profile(
        name="bookworm-gcc12-cxx20",
        image_name="hwe-machine-emulator-bookworm-gcc12-cxx20:v1",
        base_image="debian:bookworm-20250407",
        workdir=WORKDIR,
    ),
    "trixie-gcc14-cxx23": Profile(
        name="trixie-gcc14-cxx23",
        image_name="hwe-machine-emulator-trixie-gcc14-cxx23:v1",
        base_image="debian:trixie-20250811",
        workdir=WORKDIR,
    ),
}


def _common_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "make build-essential cmake pkg-config autoconf automake libtool "
        "patchelf gawk xxd procps less python3 rsync "
        "libreadline-dev libssl-dev zlib1g-dev"
    )


def _profile_os_packages(profile_name: str) -> str:
    if profile_name == "legacy-grpc-cxx17":
        return (
            f"{_common_os_packages()} "
            "libboost-coroutine-dev libboost-context-dev "
            "libboost-filesystem-dev libboost-log-dev libc-ares-dev "
            "libb64-dev libcrypto++-dev nlohmann-json3-dev "
            "libgrpc++-dev libprotobuf-dev protobuf-compiler-grpc "
            "lua5.3 liblua5.3-dev lua5.4 liblua5.4-dev luarocks"
        )
    if profile_name == "bookworm-cxx17":
        return (
            f"{_common_os_packages()} "
            "libboost1.81-dev libslirp-dev "
            "libgrpc++-dev libprotobuf-dev protobuf-compiler-grpc "
            "lua5.4 liblua5.4-dev luarocks"
        )
    if profile_name == "bookworm-gcc12-cxx20":
        return (
            f"{_common_os_packages()} "
            "lcov libboost1.81-dev libslirp-dev "
            "lua5.4 liblua5.4-dev luarocks "
            "g++-12-riscv64-linux-gnu gcc-riscv64-unknown-elf"
        )
    if profile_name == "trixie-gcc14-cxx23":
        return (
            f"{_common_os_packages()} "
            "gcovr libomp-19-dev libboost1.83-dev libslirp-dev "
            "lua5.4 liblua5.4-dev lua-check lua-socket lua-posix lua-lpeg "
            "g++-14-riscv64-linux-gnu gcc-riscv64-unknown-elf"
        )
    raise KeyError(f"unknown profile {profile_name!r}")


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LC_ALL=C.UTF-8 \
            LANG=C.UTF-8 \
            DEV_ENV_HAS_TOOLCHAIN=yes
        """
    ).strip()


def _run_commands(commands: list[str]) -> str:
    continuation = " && " + chr(92) + "\n    "
    return "RUN " + continuation.join(commands)


def _lua_modules_install(profile_name: str) -> str:
    if profile_name == "legacy-grpc-cxx17":
        versions = ("5.3", "5.4")
        modules = ("luasocket", "luasec", "luaposix", "lpeg", "md5", "dkjson")
    elif profile_name in {"bookworm-cxx17", "bookworm-gcc12-cxx20"}:
        versions = ("5.4",)
        modules = ("luasocket", "luasec", "luaposix", "lpeg", "dkjson", "luacheck")
    else:
        return ""

    commands = [
        f"luarocks --lua-version={version} install {module}"
        for version in versions
        for module in modules
    ]
    return _run_commands(commands)


def _toolchain_probe(profile_name: str) -> str:
    commands = [
        "git --version",
        "gcc --version",
        "g++ --version",
        "make --version",
        "cmake --version",
        "lua5.4 -v",
    ]
    if profile_name == "legacy-grpc-cxx17":
        commands.extend(
            [
                "lua5.3 -v",
                "riscv64-cartesi-linux-gnu-gcc --version",
                "protoc --version",
            ]
        )
    elif profile_name == "bookworm-cxx17":
        commands.extend(
            [
                "riscv64-cartesi-linux-gnu-gcc --version",
            ]
        )
    elif profile_name == "bookworm-gcc12-cxx20":
        commands.extend(
            [
                "riscv64-linux-gnu-g++-12 --version",
                "riscv64-unknown-elf-gcc --version",
            ]
        )
    else:
        commands.extend(
            [
                "riscv64-linux-gnu-g++-14 --version",
                "riscv64-unknown-elf-gcc --version",
            ]
        )
    return _run_commands(commands)


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[machine-emulator] compile hash utility at {base_commit}"
        test -f Makefile
        test -f src/Makefile
        make -j8 -C src hash
        if [[ -x src/merkle-tree-hash ]]; then
          file src/merkle-tree-hash
        elif [[ -x src/cartesi-hash-tree-hash ]]; then
          file src/cartesi-hash-tree-hash
        else
          echo "[machine-emulator] expected hash utility was not built" >&2
          exit 20
        fi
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

        if [[ -f .gitmodules ]]; then
          git submodule sync --recursive
          git submodule update --init --recursive
        fi
        """
    ).strip()


def _prepared_snapshot_script() -> str:
    return dedent(
        f"""
        find . -mindepth 2 -name .git -exec rm -rf {{}} +
        rm -rf .git
        git init --quiet
        git config user.email setup@local.invalid
        git config user.name env-builder
        git config gc.auto 0
        git add -A -- .
        git commit --quiet -m "prepared baseline snapshot"
        mkdir -p {BASE_COMMIT_PATH.rsplit('/', 1)[0]}
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class MachineEmulatorImageBase(ImageBase):

    def dockerfile(self) -> str:
        profile_name = self.profile.name
        pieces = [
            f"FROM {self.base_image}",
            "ENTRYPOINT []",
            "ENV DEBIAN_FRONTEND=noninteractive",
            _runtime_env(),
            _run_commands(
                [
                    "apt-get -o Acquire::Check-Date=false "
                    "-o Acquire::Check-Valid-Until=false update",
                    "apt-get install -y --no-install-recommends "
                    f"{_profile_os_packages(profile_name)}",
                    "rm -rf /var/lib/apt/lists/*",
                ]
            ),
        ]
        lua_install = _lua_modules_install(profile_name)
        if lua_install:
            pieces.append(lua_install)
        pieces.extend(
            [
                _toolchain_probe(profile_name),
                _run_commands(
                    [
                        "mkdir -p /workspace",
                        f"git clone https://github.com/{REPO}.git {self.workdir}",
                        f"git -C {self.workdir} fetch origin "
                        f"{PR_ONLY_HISTORY_REF}:refs/remotes/origin/pr/111/head",
                        f"git -C {self.workdir} cat-file -e "
                        "539c4a4a8b768d00f00479a011b3bd5da1cee57d^{commit}",
                        f"git -C {self.workdir} config gc.auto 0",
                        "install -D -m 0644 "
                        f"{self.workdir}/tools/rv64i-lp64-stubs/gnu/stubs-lp64.h "
                        "/usr/riscv64-linux-gnu/include/gnu/stubs-lp64.h",
                    ]
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )
        return "\n\n".join(pieces)


class MachineEmulatorImageDefault(ImageDefault):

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
                _prepared_snapshot_script(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class MachineEmulatorTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return MachineEmulatorImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return MachineEmulatorImageDefault(self.get_profile(profile_name), task)


template = MachineEmulatorTemplate()
