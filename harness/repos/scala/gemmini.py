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


REPO = "ucb-bar/gemmini"
WORKDIR = lowercase_repo_workdir(REPO)
CHIPYARD_WORKDIR = "/opt/chipyard"
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
SBT_LAUNCH_VERSION = "1.9.9"

# Candidate bases are all on the public master history.  Keeping the exact
# objects in the image makes detached case checkouts deterministic even when
# the remote default branch advances.
EXTRA_BASE_COMMITS = (
    "4850af0ca4a6f727e968081f6bdda6cced87adfc",
    "e18448963d60dfe87362ad70e0f92877cb143c3a",
    "40137e8d57175be9a3ddf574312ac61e3ef5cc49",
    "24a7e9b144c7d42ae4e0144a947639c704f6eed2",
    "c0c57114b5f318334447f7823c0f5b3be1c1698d",
    "9038c875cb3276e86ad1af42ace699f49c3e34e6",
    "f44473d24ce480112872505a92e7441b434c0be4",
    "61edc059cdbbad1d9911d1f225789f638c9038e9",
    "d9237b5a6cbdaa0e33ba8f50797d945313be3ce7",
    "2f645add683a6169640e3cbbb2ad7368550bb650",
    "3714ad569a224fb3bb105ae902dd8dcb0bfeea32",
    "c9e9b1a3fa8a5bfc9c0af495d80cfe6148119bb8",
    "7f77625786fb25735316b0317fa46617049638ea",
    "a356ec6dd6a72ee17c12e52b3dd1cec08080ef76",
    "2f1b2422bd18414491671793bb00824a1af639d2",
    "4d8f6de562e53d29fa4431957e759bc98c5b303c",
    "b631f0bd5b1fa98678247077624c631bd5b2adf8",
    "73484616cd70f75d05d824efe2f6604b88459f5d",
    "8e262b432a76d2e030ca95b711c8c79707d2f333",
    "2620d30f4ce5326afb80f1cda6f88889de0063b8",
    "d39b7b4bf587dde3becff83ecd9cf14444fa641e",
    "f0419e7f308884570a61973ea7b483ef5a306bcf",
    "bc8477c79c459268f0b286c16a368cd58182f964",
    "5718b5e30f90c9dc0d3dce66f0cb03981ea2de3f",
    "1ee85b8a3875ac0a311dc078bf542d08688a5a1d",
    "d0582572ae220b65064162a9df458ec2391aafdb",
    "3b7e5200e6af199d671dccf0373426508b2da0d2",
    "b0693c57b0fca958b7a94f63afeadd429df47e7b",
    "3db8352c1df60287054d6a3ea3ddf50df3c17378",
    "03fa3d1928b8e8f7bdba97f15beb91c1383c8f30",
    "88eb93e0c8b35b00ff76d004d2756fe30f0c3728",
    "b9ff1540c9043b7600be37cded897f4bb0a81897",
    "5b8e24ca11f69dbde4703e2602ceac55425ed631",
    "b9ccd8405d48ec9198921b9086740e2aa2e36192",
    "dc7ffc0ee6acbc946c1585c7c3816c475d0c93b1",
    "26401cc13dcac2bff17f23a58424c294e22f6aa4",
    "d48db378f5f7dabeb677cfc0536aecb7711e37ad",
    "41041bca9d77350ae56555a4c90f96ffaff0e4f2",
    "8405736ad4efaa055bb2e22d19b67fc27b7057d3",
)
CHIPYARD_COMMITS = (
    # Historical integration references retained for repository exploration.
    "56770a1a4c21ff950a232065a44139afa1565d48",
    "179dd5973433126690dcea124126800fce3bc391",
    "930f03cf68ad66fedd7366f10c0bed3f0d84ba22",
    "1e2f778a6705033d67ccbcc932e66083e4646f15",
    "76b747dc846706e898090960b9bcb2c3105e9b81",
    "939e3a9f94d5bfef9671f49c37cd3acd5fc26128",
    "481398b910fa95ec88dd578c67ba358a4d83129d",
    "117624d8eea27bafd613eec09e9b9b3e31239e08",
    "d75934b0327e8ba44973769d17794df8c2c8ee8b",
    "6b0d57d60690cc223013ea228b687b519b716c50",
    "569917e2f30616f85a841d16a92914ae98ad7184",
    "004297b6a8c01be1b2110c4cf4f9393ae1ff8805",
    "54536ed7173dd0aa7bdcc12c2d67453441c30042",
)
PROFILES = {
    "sbt-jdk8": Profile(
        name="sbt-jdk8",
        image_name="hwe-gemmini-sbt-jdk8:v10",
        base_image="eclipse-temurin:8-jdk-jammy",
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
        "device-tree-compiler iverilog verilator z3 numactl procps less "
        "gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf "
        "libffi-dev libreadline-dev zlib1g-dev libglib2.0-dev libgmp-dev "
        "libmpfr-dev libmpc-dev libboost-dev libboost-regex-dev "
        "libboost-system-dev libsystemc-dev"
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
            curl -fsSL https://repo1.maven.org/maven2/org/scala-sbt/sbt-launch/{SBT_LAUNCH_VERSION}/sbt-launch-{SBT_LAUNCH_VERSION}.jar \\
              -o /opt/sbt/sbt-launch.jar
        """
    ).strip()


def _clone_repository() -> str:
    refs = " ".join(EXTRA_BASE_COMMITS)
    chipyard_refs = " ".join(CHIPYARD_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace /opt/repoenv && \\
            git clone https://github.com/{REPO}.git {WORKDIR} && \\
            cd {WORKDIR} && \\
            for sha in {refs}; do \\
              git cat-file -e "$sha^{{commit}}"; \\
              git update-ref "refs/hwe/base/$sha" "$sha"; \\
            done && \\
            git config gc.auto 0 && \\
            git clone https://github.com/ucb-bar/chipyard.git {CHIPYARD_WORKDIR} && \\
            cd {CHIPYARD_WORKDIR} && \\
            for sha in {chipyard_refs}; do \\
              git cat-file -e "$sha^{{commit}}"; \\
              git update-ref "refs/hwe/gemmini/$sha" "$sha"; \\
            done && \\
            git config gc.auto 0 && \\
            printf '%s\\n' sbt-jdk8 > /opt/repoenv/repo_profile
        """
    ).strip()


def _profile_setup_script(profile_name: str, base_commit: str) -> str:
    if profile_name != "sbt-jdk8":
        raise ValueError(f"unknown Gemmini profile: {profile_name}")
    return dedent(
        f"""
        echo "[gemmini] prepare {profile_name} tree {base_commit}"
        test -f build.sbt
        test -f project/build.properties
        grep -F 'scalaVersion :=' build.sbt
        grep -F 'sbt.version =' project/build.properties
        grep -F 'chisel3' build.sbt
        if [[ -f CHIPYARD.hash ]]; then
          cy_sha="$(cat CHIPYARD.hash)"
          git -C {CHIPYARD_WORKDIR} cat-file -e "$cy_sha^{{commit}}"
        fi
        java -version
        """
    ).strip()


def _chipyard_setup_hook() -> str:
    """Durable dependency setup shared by default and case-owned preparation."""
    return dedent(
        """
        if [[ -f CHIPYARD.hash ]]; then
          /usr/local/bin/hwe-gemmini-chipyard "$PWD"
        fi
        """
    ).strip()


def _checkout_source_stage(base_commit: str) -> str:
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
    return dedent(
        f"""
        cd {WORKDIR}
        mapfile -t hwe_submodule_records < <(
          git ls-files -s | awk '$1 == "160000" {{print $2 "\t" $4}}'
        )
        for record in "${{hwe_submodule_records[@]}}"; do
          submodule_path="${{record#*$'\t'}}"
          if [[ -e "$submodule_path/.git" ]]; then rm -rf "$submodule_path/.git"; fi
          if [[ -d "$submodule_path" ]]; then
            find "$submodule_path" -mindepth 2 -name .git -exec rm -rf {{}} +
          fi
        done
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        for record in "${{hwe_submodule_records[@]}}"; do
          submodule_path="${{record#*$'\t'}}"
          printf '/%s/\n' "$submodule_path" >> .git/info/exclude
        done
        git add -A -- .
        for record in "${{hwe_submodule_records[@]}}"; do
          submodule_sha="${{record%%$'\t'*}}"
          submodule_path="${{record#*$'\t'}}"
          git update-index --add --cacheinfo 160000 "$submodule_sha" "$submodule_path"
        done
        git commit -m "prepared baseline snapshot"
        mkdir -p /opt/repoenv
        git rev-parse HEAD > {BASE_COMMIT_PATH}
        echo "[prepare] baseline snapshot: $(cat {BASE_COMMIT_PATH})"
        """
    ).strip()


class GemminiImageBase(ImageBase):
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
                _sbt_install(),
                "COPY build-legacy-chisel.sh /opt/build-legacy-chisel.sh",
                "RUN bash /opt/build-legacy-chisel.sh && rm -f /opt/build-legacy-chisel.sh",
                "COPY hwe-gemmini-chipyard /usr/local/bin/hwe-gemmini-chipyard",
                "RUN chmod 0755 /usr/local/bin/hwe-gemmini-chipyard",
                dedent(
                    """
                    RUN java -version && javac -version && git --version && \\
                        iverilog -V && verilator --version
                    """
                ).strip(),
                _clone_repository(),
                'ENV SBT_OPTS="$SBT_OPTS -Dsbt.sourcemode=true -XX:ReservedCodeCacheSize=512m"',
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [
            FileSpec(
                "build-legacy-chisel.sh",
                "#!/usr/bin/env bash\nset -euo pipefail\n"
                + _jvm_proxy_setup()
                + "\n"
                + dedent(
                    """
                    git clone --branch v3.1.8 --depth 1 \
                      https://github.com/chipsalliance/chisel.git /opt/chisel3-3.1.8
                    cd /opt/chisel3-3.1.8
                    test "$(git rev-parse HEAD)" = 1a9bcf0453be78ba1b7ecda73653dffc357035b1
                    # Backport the one-line upstream macro fix from
                    # 277b3979912db443aef4e1aad741ac2b3c07f42f; do not modify Gemmini.
                    sed -i 's/def toBools(implicit/def do_toBools(implicit/' \
                      chiselFrontend/src/main/scala/chisel3/core/Bits.scala
                    sed -i '/scalasbt.artifactoryonline.com/d' project/plugins.sbt
                    # Only buildinfo participates in library compilation; the
                    # retired site, coverage and publishing plugins do not.
                    sed -i '/addSbtPlugin/ { /sbt-buildinfo/!d; }' project/plugins.sbt
                    sed -i '/enablePlugins(SiteScaladocPlugin)/d; /enablePlugins(GhpagesPlugin)/d; /enablePlugins(ScalaUnidocPlugin)/d; /git.remoteRepo :=/d; /aggregate in coverageReport :=/d' build.sbt
                    sbt '++2.12.4' \
                      'set publishArtifact in (Compile, packageDoc) := false' publishLocal
                    """
                ).strip()
                + "\n",
            ),
            FileSpec(
                "sbt",
                dedent(
                    """
                    #!/usr/bin/env bash
                    set -euo pipefail
                    sbt_args=()
                    for arg in "$@"; do
                      # The repository's oldest pinned launcher (1.1.1) treats
                      # -batch as an SBT command; non-interactive execution is
                      # already ensured by the wrapper environment.
                      [[ "$arg" == "-batch" ]] && continue
                      sbt_args+=("$arg")
                    done
                    source_args=()
                    if [[ -f /opt/repoenv/firrtl-version ]]; then
                      source_args+=("-DfirrtlVersion=$(< /opt/repoenv/firrtl-version)")
                    fi
                    exec java ${SBT_OPTS:-} "${source_args[@]}" -jar /opt/sbt/sbt-launch.jar "${sbt_args[@]}"
                    """
                ).strip(),
            )
            ,
            FileSpec(
                "hwe-gemmini-chipyard",
                dedent(
                    """
                    #!/usr/bin/env bash
                    set -euo pipefail

                    gemmini_root="${1:-/workspace/gemmini}"
                    chipyard_sha="${2:-}"
                    if [[ -z "$chipyard_sha" ]]; then
                      test -f "$gemmini_root/CHIPYARD.hash"
                      chipyard_sha="$(tr -d '[:space:]' < "$gemmini_root/CHIPYARD.hash")"
                    fi
                    test -n "$chipyard_sha"

                    cd /opt/chipyard
                    git reset --hard
                    git clean -ffdx
                    git checkout --force "$chipyard_sha"
                    git clean -ffdx
                    git config --global --unset-all url.https://github.com/.insteadOf || true
                    git config --global --add url.https://github.com/.insteadOf git@github.com:
                    git config --global --add url.https://github.com/.insteadOf ssh://git@github.com/
                    git submodule sync --recursive

                    candidates=(
                      rocket-chip
                      testchipip
                      generators/rocket-chip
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
                      tools/midas-targetutils
                      tools/rocket-dsp-utils
                      tools/treadle
                      sims/firesim
                    )
                    selected=()
                    while IFS= read -r path; do
                        for candidate in "${candidates[@]}"; do
                        if [[ "$path" == "$candidate" ]]; then selected+=("$path"); fi
                      done
                    done < <(git config --file .gitmodules --get-regexp '^submodule\..*\.path$' | awk '{print $2}')
                    if (( ${#selected[@]} )); then
                      git submodule update --init --depth 1 --jobs 8 -- "${selected[@]}"
                    fi

                    for parent in rocket-chip generators/rocket-chip; do
                      [[ -f "$parent/.gitmodules" ]] || continue
                      nested_candidates=(api-config-chipsalliance chisel3 firrtl hardfloat)
                      nested_selected=()
                      while IFS= read -r path; do
                        for candidate in "${nested_candidates[@]}"; do
                          if [[ "$path" == "$candidate" ]]; then nested_selected+=("$path"); fi
                        done
                      done < <(git -C "$parent" config --file .gitmodules --get-regexp '^submodule\..*\.path$' | awk '{print $2}')
                      if (( ${#nested_selected[@]} )); then
                        git -C "$parent" submodule update --init --depth 1 --jobs 8 -- "${nested_selected[@]}"
                      fi
                    done

                    # Historical FireSim build files in these Chipyard epochs
                    # refer to the Chisel checkout through the old
                    # /root/workspace/chisel3 absolute URI.  Keep that URI
                    # resolvable without changing the checked-out sources;
                    # repeated helper calls remain safe.
                    mkdir -p /root/workspace
                    for link_spec in \
                      "chisel3 generators/rocket-chip/chisel3" \
                      "firrtl generators/rocket-chip/firrtl" \
                      "firrtl-interpreter tools/firrtl-interpreter" \
                      "treadle tools/treadle" \
                      "rocket-chip generators/rocket-chip" \
                      "testchipip generators/testchipip"; do
                      link_name="${link_spec%% *}"
                      link_target="${link_spec#* }"
                      if [[ -d "$link_target" ]]; then
                        ln -sfn "/opt/chipyard/$link_target" "/root/workspace/$link_name"
                      elif [[ "$link_name" == "chisel3" && -d tools/chisel3 ]]; then
                        ln -sfn /opt/chipyard/tools/chisel3 /root/workspace/chisel3
                      elif [[ "$link_name" == "firrtl" && -d tools/firrtl ]]; then
                        ln -sfn /opt/chipyard/tools/firrtl /root/workspace/firrtl
                      fi
                    done

                    # sbt-git/JGit checks the Chipyard worktree while loading
                    # aggregate projects.  Import the recorded Gemmini gitlink
                    # object from the full local clone before replacing that
                    # path, so JGit can resolve the index entry.
                    pinned_gemmini_sha="$(git ls-tree HEAD generators/gemmini | awk '{print $3}')"
                    if [[ -n "$pinned_gemmini_sha" ]]; then
                      git -C "$gemmini_root" fetch --no-tags origin "$pinned_gemmini_sha"
                      git -C "$gemmini_root" cat-file -e "$pinned_gemmini_sha^{commit}"
                      git fetch --no-tags "$gemmini_root" "$pinned_gemmini_sha"
                    fi

                    git submodule deinit --force -- generators/gemmini 2>/dev/null || true
                    rm -rf generators/gemmini
                    ln -s "$gemmini_root" generators/gemmini
                    printf '%s\\n' "$chipyard_sha" > /opt/repoenv/chipyard_commit.txt

                    if [[ -f /root/workspace/chisel3/build.sbt && -f /root/workspace/firrtl/build.sbt ]]; then
                      # Chisel is consumed as a library, not as its own test suite.
                      sed -i '/libraryDependencies += defaultVersions("treadle") % "test",/d' \
                        /root/workspace/chisel3/build.sbt
                      (
                        cd /root/workspace/firrtl
                        firrtl_version="$(sbt 'export version' | tail -n 1)"
                        printf '%s\\n' "$firrtl_version" > /opt/repoenv/firrtl-version
                        sbt 'set publishArtifact in (Compile, packageDoc) := false' publishLocal
                      )
                    fi
                    """
                ).strip(),
            ),
        ]


class GemminiImageDefault(ImageDefault):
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
                + _checkout_source_stage(self.task.base_commit),
                _jvm_proxy_setup(),
                _chipyard_setup_hook(),
                setup_script.rstrip(),
                _prepared_snapshot_stage(),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class GemminiTemplate(RepoTemplate):
    repo = REPO
    language = "scala"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return GemminiImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return GemminiImageDefault(self.get_profile(profile_name), task)


template = GemminiTemplate()
