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


REPO = "chipsalliance/chisel"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
SBT_LAUNCH_VERSION = "1.9.9"
EXTRA_BASE_COMMITS = (
    "cb54eed985a4732c2b283aae2e90a37f0b5f7bfd",
    "2a2546fe91375fdac76ac71fbc9e6bb50cc1de94",
    "dcdaf0bcdd5804601a6843ed5278565115bad8b4",
    "335c11e2cabfa84f7dfead2aab31a086948d96f7",
    "3e8fc5cb3e80f9f44a0caa5c408512b7d365fbf0",
    "24c94f6390004dc62e1c7e319d9ed588dcf7c4ef",
    "57848d6704d5dee8f6d363ece182058a7d84849c",
    "87aab6e413e9c12d747b3bd6541d14225c8741f4",
    "4514414832e57e6500bdf5bfad9a29b9b754c57f",
    "4a004438c8f282c4a31861e9c581745becc91683",
    "4c27713e19cb1577d694ef4927eaf3eeafc5d0b1",
    "af9793951f75b971ef71b0e06209416afa8d7801",
    "4e3ba42ca456a7a28ef7a199394d1ba9727ab019",
    "12d8c56b637e25c2b52029b605e7445ce19c6a52",
    "121c08e4e886a363b4820ab1aee2aeb4746512e7",
    "0faad7db640421ef2fa5c855289910d85a09610b",
    "c85da143cbb416f93085c8f3f1853bd8ceab55e4",
    "edf4e242eec6d3554c83eed56e249d222ae18592",
)
PROFILES = {
    "sbt-jdk8": Profile(
        name="sbt-jdk8",
        image_name="hwe-chisel-sbt-jdk8:v1",
        base_image="eclipse-temurin:8-jdk-jammy",
        workdir=WORKDIR,
    ),
    "mill-jdk21": Profile(
        name="mill-jdk21",
        image_name="hwe-chisel-mill-jdk21:v1",
        base_image="eclipse-temurin:21-jdk-jammy",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "build-essential pkg-config cmake ninja-build autoconf automake libtool "
        "python3 python3-pip procps less "
        "iverilog verilator llvm llvm-14-tools clang zlib1g-dev libffi-dev"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            COURSIER_CACHE=/root/.cache/coursier \\
            SBT_OPTS="-Xms512m -Xmx8g -Xss4m -Dsbt.supershell=false -Dsbt.log.noformat=true"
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
          export JAVA_TOOL_OPTIONS="-Dhttp.proxyHost=${proxy_host} -Dhttp.proxyPort=${proxy_port} -Dhttps.proxyHost=${proxy_host} -Dhttps.proxyPort=${proxy_port}"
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
    fetch_args = " \\\n              ".join(EXTRA_BASE_COMMITS)
    refs = " ".join(EXTRA_BASE_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace && \\
            git clone https://github.com/{REPO}.git {WORKDIR} && \\
            cd {WORKDIR} && \\
            git fetch --no-tags origin \\
              {fetch_args} && \\
            for sha in {refs}; do \\
              git update-ref "refs/hwe/base/$sha" "$sha"; \\
            done
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "sbt-jdk8":
        return dedent(
            f"""
            echo "[chisel] prepare SBT/JDK 8 tree {base_commit}"
            test -f build.sbt
            test -f project/build.properties
            java -version
            sbt "show scalaVersion"
            """
        ).strip()
    if profile_name == "mill-jdk21":
        return dedent(
            f"""
            echo "[chisel] prepare Mill/JDK 21 tree {base_commit}"
            test -f build.mill
            test ! -f build.sbt
            test -x mill
            java -version
            ./mill --version
            ./mill -i resolve __.test
            """
        ).strip()
    raise ValueError(f"unknown Chisel profile: {profile_name}")


class ChiselImageBase(ImageBase):

    def dockerfile(self) -> str:
        parts = [
            f"FROM {self.base_image}",
            "ENV DEBIAN_FRONTEND=noninteractive",
            _runtime_env(),
            dedent(
                f"""
                RUN apt-get update && \\
                    apt-get install -y --no-install-recommends {_base_os_packages()} && \\
                    ln -sf /usr/lib/llvm-14/bin/FileCheck /usr/local/bin/FileCheck && \\
                    rm -rf /var/lib/apt/lists/*
                """
            ).strip(),
        ]
        if self.profile.name == "sbt-jdk8":
            parts.append(_sbt_install())
        parts.extend(
            [
                dedent(
                    """
                    RUN java -version && \\
                        javac -version && \\
                        git --version && \\
                        iverilog -V && \\
                        verilator --version && \\
                        FileCheck --version
                    """
                ).strip(),
                _clone_repository(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )
        return "\n\n".join(parts)

    def files(self) -> list[FileSpec]:
        if self.profile.name != "sbt-jdk8":
            return []
        return [
            FileSpec(
                "sbt",
                dedent(
                    """
                    #!/usr/bin/env bash
                    set -euo pipefail
                    exec java ${SBT_OPTS:-} -jar /opt/sbt/sbt-launch.jar "$@"
                    """
                ).strip(),
            )
        ]


class ChiselImageDefault(ImageDefault):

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


class ChiselTemplate(RepoTemplate):
    repo = REPO
    language = "scala"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return ChiselImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return ChiselImageDefault(self.get_profile(profile_name), task)


template = ChiselTemplate()
