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


REPO = "logisim-evolution/logisim-evolution"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
PROFILES = {
    "ant-jdk8": Profile(
        name="ant-jdk8",
        image_name="hwe-logisim-evolution-ant-jdk8:v1",
        base_image="eclipse-temurin:8-jdk-jammy",
        workdir=WORKDIR,
    ),
    "gradle-jdk11": Profile(
        name="gradle-jdk11",
        image_name="hwe-logisim-evolution-gradle-jdk11:v1",
        base_image="eclipse-temurin:11-jdk-jammy",
        workdir=WORKDIR,
    ),
    "gradle-jdk16": Profile(
        name="gradle-jdk16",
        image_name="hwe-logisim-evolution-gradle-jdk16:v1",
        base_image="eclipse-temurin:16-jdk-focal",
        workdir=WORKDIR,
    ),
    "gradle-jdk21": Profile(
        name="gradle-jdk21",
        image_name="hwe-logisim-evolution-gradle-jdk21:v1",
        base_image="eclipse-temurin:21-jdk-jammy",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils procps less "
        "ant python3 python3-pip build-essential pkg-config "
        "xvfb xauth fonts-dejavu-core xxd iverilog verilator ghdl"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            GRADLE_USER_HOME=/root/.gradle \\
            GRADLE_OPTS="-Dorg.gradle.daemon=false -Dorg.gradle.console=plain -Xmx8g" \\
            XDG_CACHE_HOME=/root/.cache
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


def _clone_repository() -> str:
    return dedent(
        f"""
        RUN mkdir -p /workspace && \\
            git clone https://github.com/{REPO}.git {WORKDIR} && \\
            cd {WORKDIR} && \\
            test "$(git rev-parse --is-shallow-repository)" = false && \\
            git cat-file -e 949a34d9bcfe7f4f4b75dc2aec08d3314954d4f8^{{commit}} && \\
            git cat-file -e a2d9bf90526910c68e091306a4b3e49ddb917824^{{commit}}
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "ant-jdk8":
        return dedent(
            f"""
            echo "[logisim-evolution] prepare Ant/JDK 8 tree {base_commit}"
            test -f build.xml
            test -d libs
            ant -version
            ant compile
            """
        ).strip()
    if profile_name.startswith("gradle-jdk"):
        return dedent(
            f"""
            echo "[logisim-evolution] prepare Gradle tree {base_commit} with {profile_name}"
            test -f build.gradle.kts
            test -x gradlew
            ./gradlew --no-daemon --console=plain --version
            ./gradlew --no-daemon --console=plain testClasses
            """
        ).strip()
    raise ValueError(f"unknown logisim-evolution profile: {profile_name}")


class LogisimEvolutionImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                dedent(
                    f"""
                    RUN apt-get update && \\
                        apt-get install -y --no-install-recommends {_base_os_packages()} && \\
                        rm -rf /var/lib/apt/lists/*
                    """
                ).strip(),
                (
                    'ENV JDK_JAVA_OPTIONS="--add-opens=java.base/java.util=ALL-UNNAMED"'
                    if self.profile.name == "gradle-jdk16"
                    else ""
                ),
                dedent(
                    """
                    RUN java -version && \\
                        javac -version && \\
                        ant -version && \\
                        git --version && \\
                        python3 --version && \\
                        iverilog -V && \\
                        verilator --version && \\
                        ghdl --version
                    """
                ).strip(),
                _clone_repository(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )


class LogisimEvolutionImageDefault(ImageDefault):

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


class LogisimEvolutionTemplate(RepoTemplate):
    repo = REPO
    language = "java"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return LogisimEvolutionImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return LogisimEvolutionImageDefault(self.get_profile(profile_name), task)


template = LogisimEvolutionTemplate()
