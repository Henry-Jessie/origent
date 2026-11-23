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


REPO = "SpinalHDL/SpinalHDL"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
SBT_LAUNCH_VERSION = "1.10.0"
COURSIER_VERSION = "2.1.24"
SBY_COMMIT = "b1a1e98cba941ec8433f8dc27f416cd7bb7f14be"
VERILATOR_COMMIT = "e6554e061c0615eccab83c4ce48f280813fc8773"

PROFILES = {
    "legacy-sbt-jdk8": Profile(
        name="legacy-sbt-jdk8",
        image_name="hwe-spinalhdl-legacy-sbt-jdk8:v1",
        base_image="eclipse-temurin:8-jdk-jammy",
        workdir=WORKDIR,
    ),
    "modern-sbt-mill-jdk17": Profile(
        name="modern-sbt-mill-jdk17",
        image_name="hwe-spinalhdl-modern-sbt-mill-jdk17:v1",
        base_image="eclipse-temurin:17-jdk-jammy",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates ca-certificates-java bash curl wget jq patch "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils "
        "build-essential pkg-config cmake ninja-build autoconf automake libtool "
        "gperf flex bison libfl-dev help2man swig "
        "python3 python3-dev python3-pip python3-venv python-is-python3 "
        "iverilog verilator ghdl yosys z3 boolector "
        "libffi-dev libreadline-dev zlib1g-dev libboost-dev procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            COURSIER_CACHE=/root/.cache/coursier \\
            PIP_DISABLE_PIP_VERSION_CHECK=1 \\
            PIP_ROOT_USER_ACTION=ignore \\
            PYTHONUNBUFFERED=1 \\
            SBT_TEST_PARALLEL=0 \\
            VM_DEFAULT_RULES=0 \\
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


def _jvm_tool_install() -> str:
    return dedent(
        f"""
        RUN mkdir -p /opt/sbt && \\
            curl -fsSL \\
              https://repo1.maven.org/maven2/org/scala-sbt/sbt-launch/{SBT_LAUNCH_VERSION}/sbt-launch-{SBT_LAUNCH_VERSION}.jar \\
              -o /opt/sbt/sbt-launch.jar && \\
            curl -fsSL \\
              https://github.com/coursier/coursier/releases/download/v{COURSIER_VERSION}/cs-x86_64-pc-linux.gz \\
              -o /tmp/cs.gz && \\
            gzip -dc /tmp/cs.gz > /usr/local/bin/cs && \\
            chmod 0755 /usr/local/bin/cs && \\
            rm -f /tmp/cs.gz && \\
            mkdir -p /opt/mill && \\
            curl -fsSL \\
              https://repo1.maven.org/maven2/com/lihaoyi/mill-dist/1.1.0/mill-dist-1.1.0-mill.sh \\
              -o /opt/mill/mill && \\
            chmod 0755 /opt/mill/mill
        """
    ).strip()


def _launcher_files_install() -> str:
    return dedent(
        """
        COPY sbt /usr/local/bin/sbt
        COPY mill /usr/local/bin/mill
        COPY sbt-legacy.boot.properties /opt/sbt/sbt-legacy.boot.properties
        COPY sbt-legacy.repositories /opt/sbt/sbt-legacy.repositories
        RUN chmod 0755 /usr/local/bin/sbt /usr/local/bin/mill
        """
    ).strip()


def _verification_tool_install() -> str:
    return dedent(
        f"""
        RUN python3 -m pip install --no-cache-dir 'click>=8,<9' 'cocotb==1.8.1' && \\
            git init /opt/sby && \\
            git -C /opt/sby fetch --depth 1 https://github.com/YosysHQ/sby.git {SBY_COMMIT} && \\
            git -C /opt/sby checkout --detach FETCH_HEAD && \\
            make -C /opt/sby install && \\
            rm -rf /opt/sby/.git
        """
    ).strip()


def _verilator_install() -> str:
    return dedent(
        f"""
        RUN git init /opt/verilator-src && \\
            git -C /opt/verilator-src fetch --depth 1 https://github.com/verilator/verilator.git {VERILATOR_COMMIT} && \\
            git -C /opt/verilator-src checkout --detach FETCH_HEAD && \\
            cd /opt/verilator-src && \\
            autoconf && \\
            ./configure --prefix=/usr/local && \\
            make -j8 && \\
            make install && \\
            rm -rf /opt/verilator-src
        """
    ).strip()


def _clone_repository() -> str:
    return dedent(
        f"""
        RUN mkdir -p /workspace && \\
            git clone https://github.com/{REPO}.git {WORKDIR} && \\
            git -C {WORKDIR} config gc.auto 0
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name == "legacy-sbt-jdk8":
        return dedent(
            f"""
            echo "[spinalhdl] prepare legacy sbt/JDK 8 tree {base_commit}"
            test -f project/build.properties
            java -version
            sbt "show scalaVersion"
            """
        ).strip()
    if profile_name == "modern-sbt-mill-jdk17":
        return dedent(
            f"""
            echo "[spinalhdl] prepare modern sbt/Mill/JDK 17 tree {base_commit}"
            test -f build.sbt
            test -f project/build.properties
            java -version
            sbt "show scalaVersion"
            if [[ -f build.mill || -f build.sc ]]; then
              mill --version
            fi
            """
        ).strip()
    raise ValueError(f"unknown SpinalHDL profile: {profile_name}")


def _pre_checkout_submodules(
    profile_name: str,
    base_commit: str,
) -> str:
    if profile_name != "legacy-sbt-jdk8":
        return ""
    return dedent(
        f"""
        cd {WORKDIR}
        git checkout --force {base_commit}
        if [[ ! -f build.sbt && -f .gitmodules ]]; then
          git submodule update --init --recursive
        fi
        """
    ).strip()


class SpinalHDLImageBase(ImageBase):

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
                _jvm_tool_install(),
                _verification_tool_install(),
                _verilator_install(),
                _launcher_files_install(),
                *(
                    [
                        dedent(
                            """
                            COPY prewarm-legacy-sbt.sh /tmp/prewarm-legacy-sbt.sh
                            RUN bash /tmp/prewarm-legacy-sbt.sh && rm -f /tmp/prewarm-legacy-sbt.sh
                            """
                        ).strip()
                    ]
                    if self.profile.name == "legacy-sbt-jdk8"
                    else []
                ),
                dedent(
                    """
                    RUN java -version && \\
                        javac -version && \\
                        git --version && \\
                        python3 --version && \\
                        cocotb-config --version && \\
                        iverilog -V && \\
                        verilator --version && \\
                        ghdl --version && \\
                        yosys -V && \\
                        sby --version && \\
                        z3 --version
                    """
                ).strip(),
                _clone_repository(),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        files = [
            FileSpec(
                "sbt",
                dedent(
                    """
                    #!/usr/bin/env bash
                    set -euo pipefail

                    project_version=""
                    if [[ -f project/build.properties ]]; then
                      project_version="$(sed -n 's/^sbt.version=//p' project/build.properties | head -n 1)"
                    fi
                    if [[ "$project_version" == 0.13.* ]]; then
                      exec java ${SBT_OPTS:-} \\
                        -Dsbt.boot.properties=/opt/sbt/sbt-legacy.boot.properties \\
                        -Dsbt.override.build.repos=true \\
                        -Dsbt.repository.config=/opt/sbt/sbt-legacy.repositories \\
                        -jar /opt/sbt/sbt-launch.jar "$@"
                    fi
                    exec java ${SBT_OPTS:-} -jar /opt/sbt/sbt-launch.jar "$@"
                    """
                ).strip(),
            ),
            FileSpec(
                "mill",
                dedent(
                    """
                    #!/usr/bin/env bash
                    set -euo pipefail

                    if [[ -f .mill-version ]]; then
                      version="$(tr -d '[:space:]' < .mill-version)"
                    elif [[ -f .mill_version ]]; then
                      version="$(tr -d '[:space:]' < .mill_version)"
                    else
                      version="0.10.9"
                    fi
                    export MILL_VERSION="$version"
                    exec /opt/mill/mill "$@"
                    """
                ).strip(),
            ),
            FileSpec(
                "sbt-legacy.boot.properties",
                dedent(
                    """
                    [scala]
                      version: ${sbt.scala.version-auto}

                    [app]
                      org: ${sbt.organization-org.scala-sbt}
                      name: sbt
                      version: ${sbt.version-read(sbt.version)[0.13.18]}
                      class: ${sbt.main.class-sbt.xMain}
                      components: xsbti,extra
                      cross-versioned: ${sbt.cross.versioned-false}
                      resources: ${sbt.extraClasspath-}

                    [repositories]
                      local
                      typesafe-ivy-releases: https://scala.jfrog.io/artifactory/ivy-releases/, [organization]/[module]/[revision]/[type]s/[artifact](-[classifier]).[ext], bootOnly
                      maven-central

                    [boot]
                      directory: ${sbt.boot.directory-${sbt.global.base-${user.home}/.sbt}/boot/}
                      lock: ${sbt.boot.lock-true}

                    [ivy]
                      ivy-home: ${sbt.ivy.home-${user.home}/.ivy2/}
                      checksums: ${sbt.checksums-sha1,md5}
                      override-build-repos: ${sbt.override.build.repos-false}
                      repository-config: ${sbt.repository.config-${sbt.global.base-${user.home}/.sbt}/repositories}
                    """
                ).strip(),
            ),
            FileSpec(
                "sbt-legacy.repositories",
                dedent(
                    """
                    [repositories]
                      local
                      sbt-plugin-releases: https://scala.jfrog.io/artifactory/sbt-plugin-releases/, [organization]/[module]/(scala_[scalaVersion]/)(sbt_[sbtVersion]/)[revision]/[type]s/[artifact](-[classifier]).[ext]
                      typesafe-ivy-releases: https://scala.jfrog.io/artifactory/ivy-releases/, [organization]/[module]/[revision]/[type]s/[artifact](-[classifier]).[ext]
                      sparetimelabs: http://www.sparetimelabs.com/maven2/
                      maven-central
                    """
                ).strip(),
            ),
        ]
        if self.profile.name == "legacy-sbt-jdk8":
            files.append(
                FileSpec(
                    "prewarm-legacy-sbt.sh",
                    "\n\n".join(
                        [
                            "#!/usr/bin/env bash\nset -euo pipefail",
                            _jvm_proxy_setup(),
                            dedent(
                                """
                                mkdir -p /tmp/spinalhdl-sbt-prewarm/project
                                printf 'sbt.version=0.13.7\n' > /tmp/spinalhdl-sbt-prewarm/project/build.properties
                                cd /tmp/spinalhdl-sbt-prewarm
                                sbt "show sbtVersion"
                                rm -rf /tmp/spinalhdl-sbt-prewarm
                                """
                            ).strip(),
                        ]
                    ),
                )
            )
        return files


class SpinalHDLImageDefault(ImageDefault):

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
            part
            for part in [
                "#!/usr/bin/env bash\nset -euo pipefail",
                _pre_checkout_submodules(
                    self.profile.name,
                    self.task.base_commit,
                ),
                checkout_source_stage(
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
            if part.strip()
        )
        return [FileSpec("prepare.sh", body + "\n")]


class SpinalHDLTemplate(RepoTemplate):
    repo = REPO
    language = "scala"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return SpinalHDLImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return SpinalHDLImageDefault(self.get_profile(profile_name), task)


template = SpinalHDLTemplate()
