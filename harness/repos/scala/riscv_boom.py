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


REPO = "riscv-boom/riscv-boom"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
SBT_LAUNCH_VERSION = "1.9.9"
CANDIDATE_BASE_COMMITS = (
    "78d9b0c7fb764bbb37a4e0ff069d104163755bf8",
    "733ef4263d0665ce5854db0b2b1b5fc034cb95d9",
    "89c295d943aca6eaea091fea744a2101a1f0678d",
    "a0e6b67fb3bdf25627af34c5d471e2ead44a1346",
    "41761a267a28efcae74b986ac3a5fbbcc6ce78f0",
    "aaf42c950cd1620d7b6c4e6cc22b43aa306f3739",
    "ea0ef4e135452f22bbe6abf5d98351bd22c846bc",
    "21021c3592f2c5d6f4046a68c8d2193540e303ae",
    "4894a1f1fc38183014233587c09890bb43a96870",
    "222a5ee221548679fd2b8c6f16524de2169de06a",
    "95fee39b88c848c7a3b047942b64ac58dd71e6d0",
    "30752480627e3d12d67f3255c101ef29e4ea1da6",
    "4e1d74af2401a2a63eab37ff96e9c79eff34c61f",
    "a296d002e52a27e8a55e690daf493b3f2ccdb09f",
    "893f78d5180af512684022a6701958b2e6e999ec",
    "39609f63df1f762c06948452a2b22144b97abb85",
    "3fa27cfe6bc064d6eee22f1f610eea7e2a3385a4",
    "15ecf20fb66322a19370288e7e76452d15e13083",
    "a21928da8b7510678c2a6a1daa8cc154ca1cd2fd",
    "3c545e5b80d46d61de2dd3c76907d00900a9e738",
    "4cd347ed51f8bdf98d2d1868cf1530d845539613",
    "c6a028b6fe0e2a230a8be1a18d32537739b6f700",
    "09c7cec0ce2d9120de52c6c89049d773d286e7e1",
    "8d3162cbbe6f0db19a39a2f22226ab9eb6edea31",
    "e7cb77f6aea76b810f3b9a8fc95889ca4e351a49",
    "848795715f721b6a88887283179176474a1496b8",
    "146c626529facfea4a44e9bb850e333da48250a7",
    "0973c0142c3679077f1e09278e8565f6b193938b",
    "f2ab3e33b13e5311766e0fcede638a239afd4c4b",
    "67fb4ce6610f56864c4c232176261fd57629efd3",
    "d0c55205de59232eb7cb1403d418a36e667886c4",
    "96616414e17474c4196ddea00ce9ea41d52dc143",
    "46eb276e7a4232f29ecb6fadffb89b313f675636",
    "e4141af20eb6f9d6fa821cad71d81b1c44f205e2",
    "f409b6853190f817201fa9aad87361d330b1d05d",
    "1b16ec3c7c04f6d312a6d15249e3dee2eb8df3b3",
    "ae448857a8511902fad98257179a8205a3c03518",
    "397992d535d14d38658e8503a5ededa3430bb352",
    "f5e0621c17358f830acd732eccedc8c55f75a5b6",
    "de94dfcee885c806bfa6d897363a4da9dad46b9f",
    "b0eef4743f5e015fe4748156c96731cad1813064",
    "6b7e26e697d0be68f0946244f7fb867903bc1738",
    "fd25e9b5b5805c3eb537c5603a5fba33209faf99",
    "d2a64f7ca9fd914d9c686cb23edcd32d3465a02e",
    "b4283f3c07e1833d50d695dc3fc2b2734726b598",
    "7184be9db9d48bd01689cf9dd429a4ac32b21105",
    "08f6b0354eda2f11bfd94b39a07d6f5ac86ac386",
    "2a5800daf9745dabf3af5529d34464e083c2b950",
)
PROFILES = {
    "legacy-jdk8": Profile(
        name="legacy-jdk8",
        image_name="hwe-riscv-boom-legacy-jdk8:v1",
        base_image="eclipse-temurin:8-jdk-jammy",
        workdir=WORKDIR,
    ),
    "modern-jdk17": Profile(
        name="modern-jdk17",
        image_name="hwe-riscv-boom-modern-jdk17:v1",
        base_image="eclipse-temurin:17-jdk-jammy",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils rsync "
        "build-essential gcc g++ gfortran make ccache pkg-config cmake ninja-build "
        "autoconf automake autotools-dev libtool flex bison gawk bc texinfo help2man "
        "python3 python3-dev python3-pip python3-venv device-tree-compiler "
        "iverilog verilator z3 libz3-dev llvm clang "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf "
        "libboost-dev libboost-regex-dev libfl-dev zlib1g-dev libffi-dev "
        "libgmp-dev libmpfr-dev libmpc-dev libexpat1-dev libusb-1.0-0-dev "
        "libftdi1-dev libreadline-dev libncurses-dev procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            COURSIER_CACHE=/root/.cache/coursier \\
            RISCV=/opt/riscv \\
            PATH=/opt/riscv/bin:$PATH \\
            MAKEFLAGS=-j8 \\
            SBT_OPTS="-Xms512m -Xmx12g -Xss8m -Dsbt.supershell=false -Dsbt.log.noformat=true"
        """
    ).strip()


def _jvm_proxy_setup() -> str:
    return dedent(
        """
        proxy_url="${HTTPS_PROXY:-${https_proxy:-${HTTP_PROXY:-${http_proxy:-}}}}"
        if [[ -n "$proxy_url" ]]; then
          proxy_authority="${proxy_url#*://}"
          proxy_authority="${proxy_authority##*@}"
          proxy_authority="${proxy_authority%%/*}"
          proxy_host="${proxy_authority%:*}"
          proxy_port="${proxy_authority##*:}"
          export JAVA_TOOL_OPTIONS="${JAVA_TOOL_OPTIONS:-} -Dhttp.proxyHost=${proxy_host} -Dhttp.proxyPort=${proxy_port} -Dhttps.proxyHost=${proxy_host} -Dhttps.proxyPort=${proxy_port}"
        fi
        """
    ).strip()


def _sbt_install() -> str:
    return dedent(
        f"""
        COPY sbt /usr/local/bin/sbt
        RUN chmod 0755 /usr/local/bin/sbt && \\
            mkdir -p /opt/sbt && \\
            curl -fsSL \\
              https://repo1.maven.org/maven2/org/scala-sbt/sbt-launch/{SBT_LAUNCH_VERSION}/sbt-launch-{SBT_LAUNCH_VERSION}.jar \\
              -o /opt/sbt/sbt-launch.jar
        """
    ).strip()


def _clone_repository() -> str:
    refs = " ".join(CANDIDATE_BASE_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace /opt/riscv/bin && \\
            git clone --no-single-branch https://github.com/{REPO}.git {WORKDIR} && \\
            cd {WORKDIR} && \\
            for sha in {refs}; do \\
              git cat-file -e "$sha^{{commit}}"; \\
              git update-ref "refs/hwe/base/$sha" "$sha"; \\
            done
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-jdk8":
        return dedent(
            f"""
            echo "[riscv-boom] prepare legacy JVM tree {base_commit}"
            test -f build.sbt
            test ! -f build.sc
            java -version
            # Early BOOM revisions are companion-project generators and often
            # have no project/build.properties.  Invoking the fallback modern
            # launcher here would create a 1.9.9 pin in that historical tree.
            # Case-owned preparation must use the exact boom-template,
            # Rocket Chip, or Chipyard launcher for the selected revision.
            grep -Eq 'scalaVersion[[:space:]]*:=' build.sbt
            """
        ).strip()
    if profile_name == "modern-jdk17":
        return dedent(
            f"""
            echo "[riscv-boom] prepare modern JVM tree {base_commit}"
            test -f build.sbt
            test -f build.sc
            test -f project/build.properties
            java -version
            sbt -batch "show scalaVersion"
            """
        ).strip()
    raise ValueError(f"unknown riscv-boom profile: {profile_name}")


class RiscvBoomImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                dedent(
                    f"""
                    RUN apt-get -o Acquire::Check-Date=false update && \\
                        apt-get install -y --no-install-recommends {_base_os_packages()} && \\
                        mkdir -p /opt/riscv/bin && \\
                        for tool in /usr/bin/riscv64-unknown-elf-*; do \\
                          ln -sf "$tool" "/opt/riscv/bin/${{tool##*/}}"; \\
                        done && \\
                        rm -rf /var/lib/apt/lists/*
                    """
                ).strip(),
                _sbt_install(),
                dedent(
                    """
                    RUN java -version && \\
                        javac -version && \\
                        git --version && \\
                        sbt --script-version && \\
                        iverilog -V && \\
                        verilator --version && \\
                        riscv64-unknown-elf-gcc --version && \\
                        dtc --version && \\
                        z3 --version
                    """
                ).strip(),
                _clone_repository(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [
            FileSpec(
                "sbt",
                dedent(
                    """
                    #!/usr/bin/env bash
                    set -euo pipefail
                    if [[ "${1:-}" == "--script-version" ]]; then
                      echo "sbt-launch 1.9.9"
                      exit 0
                    fi
                    java_args=()
                    launcher_args=()
                    for arg in "$@"; do
                      case "$arg" in
                        -batch|--batch) ;;
                        -offline|--offline) java_args+=("-Dsbt.offline=true") ;;
                        *) launcher_args+=("$arg") ;;
                      esac
                    done
                    exec java ${SBT_OPTS:-} "${java_args[@]}" -jar /opt/sbt/sbt-launch.jar "${launcher_args[@]}"
                    """
                ).strip(),
            )
        ]


class RiscvBoomImageDefault(ImageDefault):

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
                _jvm_proxy_setup(),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class RiscvBoomTemplate(RepoTemplate):
    repo = REPO
    language = "scala"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return RiscvBoomImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return RiscvBoomImageDefault(self.get_profile(profile_name), task)


template = RiscvBoomTemplate()
