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


REPO = "ucb-bar/chipyard"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
SBT_LAUNCH_VERSION = "1.9.9"
EXTRA_BASE_COMMITS = (
    # These are the only candidate bases not reachable from the current main
    # branch.  Pinning refs prevents later garbage collection from dropping
    # them inside long-lived repository images.
    "b253ab12d04ed53a610d1f3441b7ae1abb7dcfc1",
    "c12e89b1d53f27ffb4bd2bc9a527207775ea261f",
)
VERILATOR_RELEASES = {
    "legacy-sbt-jdk8-verilator4": (
        "4.226",
        "70bc941d86e4810253d51aa94898b0802d916ab76296a398f8ceb8798122c9be",
    ),
    "modern-sbt-jdk20-verilator5": (
        "5.022",
        "3c2f5338f4b6ce7e2f47a142401acdd18cbf4c5da06092618d6d036c0afef12d",
    ),
}
PROFILES = {
    "legacy-sbt-jdk8-verilator4": Profile(
        name="legacy-sbt-jdk8-verilator4",
        image_name="hwe-chipyard-legacy-sbt-jdk8-verilator4:v4",
        base_image="eclipse-temurin:8-jdk-jammy",
        workdir=WORKDIR,
    ),
    "modern-sbt-jdk20-verilator5": Profile(
        name="modern-sbt-jdk20-verilator5",
        image_name="hwe-chipyard-modern-sbt-jdk20-verilator5:v4",
        base_image="eclipse-temurin:20-jdk-jammy",
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates ca-certificates-java bash curl wget jq patch rsync "
        "diffutils xz-utils unzip zip tar gzip bzip2 file findutils coreutils "
        "util-linux build-essential pkg-config cmake ninja-build autoconf "
        "automake libtool gperf flex bison libfl-dev help2man perl swig ccache "
        "python3 python3-dev python3-pip python3-venv python-is-python3 "
        "device-tree-compiler iverilog z3 numactl procps less "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf "
        "libffi-dev libreadline-dev zlib1g-dev libglib2.0-dev libgmp-dev "
        "libmpfr-dev libmpc-dev libboost-dev libboost-regex-dev "
        "libboost-system-dev libsystemc-dev"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            COURSIER_CACHE=/root/.cache/coursier \
            PIP_DISABLE_PIP_VERSION_CHECK=1 \
            PIP_ROOT_USER_ACTION=ignore \
            PYTHONUNBUFFERED=1 \
            RISCV=/opt/riscv \
            MAKEFLAGS=-j8 \
            SBT_OPTS="-Dsbt.ivy.home=/root/.ivy2 -Dsbt.global.base=/root/.sbt -Dsbt.boot.directory=/root/.sbt/boot -Dsbt.supershell=false -Dsbt.log.noformat=true"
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
        RUN mkdir -p /opt/sbt && \
            curl -fsSL --retry 5 \
              https://repo1.maven.org/maven2/org/scala-sbt/sbt-launch/{SBT_LAUNCH_VERSION}/sbt-launch-{SBT_LAUNCH_VERSION}.jar \
              -o /opt/sbt/sbt-launch.jar

        COPY sbt /usr/local/bin/sbt
        RUN chmod 0755 /usr/local/bin/sbt
        """
    ).strip()


def _verilator_install(profile_name: str) -> str:
    version, checksum = VERILATOR_RELEASES[profile_name]
    archive = f"verilator-v{version}.tar.gz"
    return dedent(
        f"""
        RUN curl -fsSL --retry 5 \
              https://github.com/verilator/verilator/archive/refs/tags/v{version}.tar.gz \
              -o /tmp/{archive} && \
            echo "{checksum}  /tmp/{archive}" | sha256sum -c - && \
            mkdir -p /tmp/verilator-src && \
            tar -xzf /tmp/{archive} --strip-components=1 -C /tmp/verilator-src && \
            cd /tmp/verilator-src && \
            autoconf && \
            ./configure --prefix=/opt/verilator-{version} && \
            make -j8 && \
            make install && \
            rm -rf /tmp/{archive} /tmp/verilator-src

        ENV PATH=/opt/verilator-{version}/bin:$PATH
        """
    ).strip()


def _riscv_compat_prefix() -> str:
    return dedent(
        """
        RUN mkdir -p /opt/riscv/bin /opt/riscv/lib /opt/riscv/share && \
            for tool in /usr/bin/riscv64-unknown-elf-*; do \
              ln -sf "$tool" "/opt/riscv/bin/${tool##*/}"; \
            done
        """
    ).strip()


def _clone_repository(profile_name: str) -> str:
    extra = " ".join(EXTRA_BASE_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace /opt/repoenv && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            git -C {WORKDIR} fetch --no-tags origin {extra} && \
            git -C {WORKDIR} update-ref refs/hwe/base/{EXTRA_BASE_COMMITS[0]} {EXTRA_BASE_COMMITS[0]} && \
            git -C {WORKDIR} update-ref refs/hwe/base/{EXTRA_BASE_COMMITS[1]} {EXTRA_BASE_COMMITS[1]} && \
            git -C {WORKDIR} config gc.auto 0 && \
            printf '%s\\n' {profile_name} > /opt/repoenv/repo_profile
        """
    ).strip()


def _checkout_source_stage(base_commit: str) -> str:
    # Preserve the original Git metadata until case-owned preparation has had a
    # chance to initialize the exact submodules recorded by the historical tree.
    return dedent(
        f"""
        cd {WORKDIR}
        git reset --hard
        git clean -ffdx
        git submodule foreach --recursive 'git reset --hard && git clean -ffdx' || true
        git submodule deinit --all --force || true
        git checkout --force {base_commit}
        git clean -ffdx
        git submodule sync --recursive
        """
    ).strip()


def _prepared_snapshot_stage() -> str:
    # Vendored submodule contents remain available to tests, while synthetic
    # gitlinks keep superproject patches containing submodule bumps applicable.
    return dedent(
        f"""
        cd {WORKDIR}
        mapfile -t hwe_submodule_records < <(
          git ls-files -s | awk '$1 == "160000" {{print $2 "\\t" $4}}'
        )
        mapfile -t hwe_initialized_markers < <(find . -depth -mindepth 2 -name .git -print)
        for record in "${{hwe_submodule_records[@]}}"; do
          submodule_path="${{record#*$'\\t'}}"
          if [[ -e "$submodule_path/.git" ]]; then
            rm -rf "$submodule_path/.git"
          fi
          if [[ -d "$submodule_path" ]]; then
            find "$submodule_path" -mindepth 2 -name .git -exec rm -rf {{}} +
          fi
        done

        rm -rf .git
        # Snapshot dependencies from the inside out without upstream history.
        for marker in "${{hwe_initialized_markers[@]}}"; do
          submodule_path="${{marker%/.git}}"
          git -C "$submodule_path" init --quiet
          git -C "$submodule_path" add -A -- .
          git -C "$submodule_path" -c user.name=env-builder -c user.email=setup@local.invalid \\
            commit --quiet --allow-empty -m "prepared dependency baseline"
        done
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        for record in "${{hwe_submodule_records[@]}}"; do
          submodule_path="${{record#*$'\\t'}}"
          printf '/%s/\\n' "$submodule_path" >> .git/info/exclude
        done
        git add -A -- .
        for record in "${{hwe_submodule_records[@]}}"; do
          submodule_sha="${{record%%$'\\t'*}}"
          submodule_path="${{record#*$'\\t'}}"
          if [[ -e "$submodule_path/.git" ]]; then
            submodule_sha="$(git -C "$submodule_path" rev-parse HEAD)"
          fi
          git update-index --add --cacheinfo 160000 "$submodule_sha" "$submodule_path"
        done
        git commit -m "prepared baseline snapshot"
        mkdir -p /opt/repoenv
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    version, _ = VERILATOR_RELEASES[profile_name]
    return dedent(
        f"""
        echo "[chipyard] prepare {profile_name} tree {base_commit}"
        test -f build.sbt
        /usr/local/bin/hwe-chipyard-init-core-submodules
        java -version
        javac -version
        verilator --version | grep -F "Verilator {version}"
        # Historical root Chipyard SBT imports optional FireSim workspace
        # projects.  Probe its checked-out Rocket Chip build directly.  Modern
        # trees use the root SBT epoch (the Rocket Chip sub-build can still pin an
        # older SBT that is incompatible with the profile JDK).
        sbt_project="."
        if [[ "{profile_name}" == legacy-sbt-jdk8-verilator4 ]]; then
          if [[ -f generators/rocket-chip/build.sbt ]]; then
            sbt_project="generators/rocket-chip"
          elif [[ -f rocket-chip/build.sbt ]]; then
            sbt_project="rocket-chip"
          fi
        fi
        (cd "$sbt_project" && sbt "show scalaVersion")
        """
    ).strip()


class ChipyardImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                dedent(
                    f"""
                    RUN apt-get -o Acquire::Check-Date=false update && \
                        apt-get install -y --no-install-recommends {_base_os_packages()} && \
                        rm -rf /var/lib/apt/lists/*
                    """
                ).strip(),
                _sbt_install(),
                _verilator_install(self.profile.name),
                _riscv_compat_prefix(),
                "COPY hwe-chipyard-init-core-submodules /usr/local/bin/hwe-chipyard-init-core-submodules",
                dedent(
                    """
                    RUN chmod 0755 /usr/local/bin/hwe-chipyard-init-core-submodules && \
                        java -version && \
                        javac -version && \
                        git --version && \
                        gcc --version && \
                        g++ --version && \
                        make --version && \
                        verilator --version && \
                        iverilog -V && \
                        dtc --version && \
                        riscv64-unknown-elf-gcc --version
                    """
                ).strip(),
                _clone_repository(self.profile.name),
                'ENV SBT_OPTS="$SBT_OPTS -Dsbt.sourcemode=true"',
                'ENV JAVA_TOOL_OPTIONS="-XX:ReservedCodeCacheSize=512m"',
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

                    launcher=/opt/sbt/sbt-launch.jar
                    if [[ -f scripts/sbt-launch.jar ]]; then
                      launcher="$PWD/scripts/sbt-launch.jar"
                    elif [[ -f generators/rocket-chip/sbt-launch.jar ]]; then
                      launcher="$PWD/generators/rocket-chip/sbt-launch.jar"
                    elif [[ -f rocket-chip/sbt-launch.jar ]]; then
                      launcher="$PWD/rocket-chip/sbt-launch.jar"
                    fi
                    # Several commit-bundled launchers treat the conventional
                    # launcher switches as SBT shell commands.  Accept those
                    # switches at the repository boundary but do not forward
                    # them into historical SBT command parsing.
                    sbt_args=()
                    for arg in "$@"; do
                      case "$arg" in
                        -batch|--batch|-error|--error) continue ;;
                        *) sbt_args+=("$arg") ;;
                      esac
                    done
                    exec java -Xms512m -Xmx8g -Xss4m ${SBT_JAVA_OPTS:-} \
                      ${SBT_OPTS:-} -jar "$launcher" "${sbt_args[@]}"
                    """
                ).strip(),
            ),
            FileSpec(
                "hwe-chipyard-init-core-submodules",
                dedent(
                    """
                    #!/usr/bin/env bash
                    set -euo pipefail

                    test -f .gitmodules || exit 0
                    git config --global --replace-all url.https://github.com/.insteadOf git@github.com:
                    git config --global --add url.https://github.com/.insteadOf ssh://git@github.com/
                    git submodule sync --recursive
                    candidates=(
                      rocket-chip
                      testchipip
                      generators/rocket-chip
                      generators/boom
                      generators/ariane
                      generators/constellation
                      generators/cva6
                      generators/fft-generator
                      generators/gemmini
                      generators/hwacha
                      generators/ibex
                      generators/icenet
                      generators/mempress
                      generators/nvdla
                      generators/riscv-sodor
                      generators/sha3
                      generators/sifive-cache
                      generators/testchipip
                      generators/sifive-blocks
                      generators/hardfloat
                      generators/diplomacy
                      generators/rocket-chip-blocks
                      generators/rocket-chip-inclusive-cache
                      tools/api-config-chipsalliance
                      tools/barstools
                      tools/cde
                      tools/chisel3
                      tools/chisel-testers
                      tools/dsptools
                      tools/firrtl
                      tools/firrtl2
                      tools/firrtl-interpreter
                      tools/fixedpoint
                      tools/rocket-dsp-utils
                      tools/treadle
                      sims/firesim
                    )
                    selected=()
                    while IFS= read -r path; do
                      for candidate in "${candidates[@]}"; do
                        if [[ "$path" == "$candidate" ]]; then
                          selected+=("$path")
                        fi
                      done
                    done < <(git config --file .gitmodules --get-regexp '^submodule\\..*\\.path$' | awk '{print $2}')
                    if (( ${#selected[@]} )); then
                      git submodule update --init --jobs 8 -- "${selected[@]}"
                    fi

                    # The 2019 top-level rocket-chip repository contains
                    # unrelated nested toolchains and torture workloads.  SBT
                    # needs only these nested source dependencies.
                    for parent in rocket-chip generators/rocket-chip; do
                      [[ -f "$parent/.gitmodules" ]] || continue
                      nested_candidates=(
                        api-config-chipsalliance
                        chisel3
                        firrtl
                        hardfloat
                      )
                      nested_selected=()
                      while IFS= read -r path; do
                        for candidate in "${nested_candidates[@]}"; do
                          if [[ "$path" == "$candidate" ]]; then
                            nested_selected+=("$path")
                          fi
                        done
                      done < <(git -C "$parent" config --file .gitmodules --get-regexp '^submodule\\..*\\.path$' | awk '{print $2}')
                      if (( ${#nested_selected[@]} )); then
                        git -C "$parent" submodule update --init --jobs 8 -- "${nested_selected[@]}"
                      fi
                    done

                    # sbt-sriracha resolves these projects below its native
                    # workspace directory. Select the actual checkout layout.
                    mkdir -p /root/workspace
                    for module in chisel3 firrtl; do
                      for source in "tools/$module" "generators/rocket-chip/$module" "rocket-chip/$module"; do
                        if [[ -f "$source/build.sbt" ]]; then
                          ln -sfn "$PWD/$source" "/root/workspace/$module"
                          break
                        fi
                      done
                    done
                    """
                ).strip(),
            ),
        ]


class ChipyardImageDefault(ImageDefault):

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
                "#!/usr/bin/env bash\nset -euo pipefail",
                _checkout_source_stage(self.task.base_commit),
                _jvm_proxy_setup(),
                setup_script.rstrip(),
                _prepared_snapshot_stage(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class ChipyardTemplate(RepoTemplate):
    repo = REPO
    language = "scala"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return ChipyardImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return ChipyardImageDefault(self.get_profile(profile_name), task)


template = ChipyardTemplate()
