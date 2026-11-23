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


REPO = "ZigEmbeddedGroup/microzig"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "debian:bookworm"
ZIG_010_JUL_VERSION = "0.10.0-dev.2859"
ZIG_010_JUL_FULL_VERSION = "0.10.0-dev.2859+0101a5f75"
ZIG_010_JUL_URL = (
    "https://web.archive.org/web/20220707104231id_/"
    "https://ziglang.org/builds/"
    "zig-linux-x86_64-0.10.0-dev.2859+0101a5f75.tar.xz"
)
ZIG_010_JUL_SHA256 = (
    "6e349c9bcc1f856f85890b3d32b8dc238b9bc22e1375b4a437b77ba1306c7d02"
)
ZIG_010_AUG_VERSION = "0.10.0-dev.3685"
ZIG_010_AUG_FULL_VERSION = "0.10.0-dev.3685+dae7aeb33"
ZIG_010_AUG_URL = (
    "https://web.archive.org/web/20221222035724id_/"
    "https://ziglang.org/builds/"
    "zig-linux-x86_64-0.10.0-dev.3685+dae7aeb33.tar.xz"
)
ZIG_010_AUG_SHA256 = (
    "dfc8f5ecb651342f1fc2b2828362b62f74fadac9931bda785b80bf7ecfcfabb2"
)
ZIG_011_DEV_VERSION = "0.11.0-dev.2563"
ZIG_011_DEV_FULL_VERSION = "0.11.0-dev.2563+35f9c8444"
ZIG_011_DEV_URL = (
    "https://registry.npmjs.org/@oven/zig-linux-x64/-/"
    "zig-linux-x64-0.11.0-dev.2563.tgz"
)
ZIG_011_DEV_SHA512 = (
    "f1d614c966bcf68e092a44a4cfcd84cc7530d74d2be8693a73a39eb9438cfda2"
    "5b5d032131c9cb04c2dbbca3e0acea3f53aff106567c236b1fd848b51befbbbc"
)
ZIG_VERSIONS = (
    "0.9.1",
    "0.10.1",
    "0.11.0",
    "0.12.0",
    "0.13.0",
    "0.14.0",
    "0.14.1",
    "0.15.1",
)
PROFILES = {
    "zig-toolchain-history": Profile(
        name="zig-toolchain-history",
        image_name="hwe-microzig-zig-toolchain-history:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git git-lfs ca-certificates bash curl jq patch diffutils file findutils "
        "xz-utils unzip zip tar gzip bzip2 make gcc g++ libc6-dev pkg-config "
        "cmake ninja-build python3 python3-venv python3-pip python3-yaml "
        "sqlite3 libsqlite3-dev gcc-avr binutils-avr avr-libc procps less"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LC_ALL=C.UTF-8 \
            LANG=C.UTF-8 \
            ZIG_GLOBAL_CACHE_DIR=/opt/zig-cache/global
        """
    ).strip()


def _zig_bootstrap_script() -> str:
    versions = " ".join(ZIG_VERSIONS)
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        versions=({versions})
        index=/tmp/zig-download-index.json
        curl --fail --location --retry 5 --retry-delay 2 \
          https://ziglang.org/download/index.json --output "$index"

        mkdir -p /opt/zig /opt/zig-cache/global /opt/zig-cache/local
        for version in "${{versions[@]}}"; do
          url="$(jq -er --arg version "$version" \
            '.[$version]["x86_64-linux"].tarball' "$index")"
          expected="$(jq -er --arg version "$version" \
            '.[$version]["x86_64-linux"].shasum' "$index")"
          archive="/tmp/zig-${{version}}.tar.xz"
          curl --fail --location --retry 5 --retry-delay 2 \
            "$url" --output "$archive"
          printf '%s  %s\n' "$expected" "$archive" | sha256sum --check -
          mkdir -p "/opt/zig/${{version}}"
          tar -xJf "$archive" --strip-components=1 -C "/opt/zig/${{version}}"
          "/opt/zig/${{version}}/zig" version
          rm -f "$archive"
        done
        rm -f "$index"

        dev_version={ZIG_011_DEV_VERSION}
        dev_archive="/tmp/zig-${{dev_version}}.tgz"
        curl --fail --location --retry 5 --retry-delay 2 \
          {ZIG_011_DEV_URL} --output "$dev_archive"
        printf '%s  %s\n' \
          {ZIG_011_DEV_SHA512} "$dev_archive" | sha512sum --check -
        mkdir -p "/opt/zig/${{dev_version}}"
        tar -xzf "$dev_archive" --strip-components=1 \
          -C "/opt/zig/${{dev_version}}"
        test "$("/opt/zig/${{dev_version}}/zig" version)" = \
          {ZIG_011_DEV_FULL_VERSION}
        rm -f "$dev_archive"
        """
    ).strip()


def _zig_legacy_nightly_script() -> str:
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        install_nightly() {{
          local version="$1"
          local full_version="$2"
          local url="$3"
          local expected="$4"
          local archive="/tmp/zig-${{version}}.tar.xz"

          curl --fail --location --retry 5 --retry-delay 2 \
            "$url" --output "$archive"
          printf '%s  %s\n' "$expected" "$archive" | sha256sum --check -
          mkdir -p "/opt/zig/${{version}}"
          tar -xJf "$archive" --strip-components=1 -C "/opt/zig/${{version}}"
          test "$("/opt/zig/${{version}}/zig" version)" = "$full_version"
          rm -f "$archive"
        }}

        install_nightly \
          {ZIG_010_JUL_VERSION} \
          {ZIG_010_JUL_FULL_VERSION} \
          '{ZIG_010_JUL_URL}' \
          {ZIG_010_JUL_SHA256}
        install_nightly \
          {ZIG_010_AUG_VERSION} \
          {ZIG_010_AUG_FULL_VERSION} \
          '{ZIG_010_AUG_URL}' \
          {ZIG_010_AUG_SHA256}
        """
    ).strip()


def _zig_router_script() -> str:
    return dedent(
        r"""
        #!/usr/bin/env bash
        set -euo pipefail

        version="${HWE_ZIG_VERSION:-}"
        if [[ -z "$version" && -s /opt/repoenv/zig-version.txt ]]; then
          version="$(tr -d '[:space:]' </opt/repoenv/zig-version.txt)"
        fi
        if [[ -z "$version" && -f build.zig.zon ]]; then
          version="$(sed -nE \
            's/.*minimum_zig_version[[:space:]]*=[[:space:]]*"([0-9]+[.][0-9]+[.][0-9]+)".*/\1/p' \
            build.zig.zon | head -n1)"
        fi
        version="${version:-0.15.1}"

        case "$version" in
          0.9.*) version=0.9.1 ;;
          0.10.0-dev.2859*) version=0.10.0-dev.2859 ;;
          0.10.0-dev.3685*) version=0.10.0-dev.3685 ;;
          0.10.*) version=0.10.1 ;;
          0.11.0-dev.2563*) version=0.11.0-dev.2563 ;;
          0.11.*) version=0.11.0 ;;
          0.12.*) version=0.12.0 ;;
          0.13.*) version=0.13.0 ;;
          0.14.0) ;;
          0.14.*) version=0.14.1 ;;
          0.15.*) version=0.15.1 ;;
          *)
            echo "unsupported MicroZig Zig version: $version" >&2
            exit 20
            ;;
        esac

        # Recent aggregate BSP, simulator, and regz graphs can launch hundreds
        # of compiler processes. Keep three concurrent repository workers
        # below the prepared container's 2,048-PID limit unless the case has
        # already chosen an explicit job count.
        if [[ "${1:-}" == build && "$version" =~ ^0\.(13|14|15)\. ]]; then
          has_job_limit=false
          for arg in "$@"; do
            if [[ "$arg" == -j || "$arg" == -j[0-9]* ]]; then
              has_job_limit=true
              break
            fi
          done
          if [[ "$has_job_limit" == false ]]; then
            exec "/opt/zig/${version}/zig" build -j2 "${@:2}"
          fi
        fi
        exec "/opt/zig/${version}/zig" "$@"
        """
    ).strip()


def _zig_selector_script() -> str:
    return dedent(
        r"""
        #!/usr/bin/env bash
        set -euo pipefail

        commit="${1:?base commit is required}"
        output="${2:-/opt/repoenv/zig-version.txt}"
        explicit=""
        minimum=""

        for workflow in .github/workflows/ci.yml .github/workflows/build.yml; do
          if [[ -f "$workflow" ]]; then
            explicit="$(grep -oE 'ZIG_VERSION:[[:space:]]*[0-9]+[.][0-9]+[.][0-9]+' "$workflow" \
              | grep -oE '[0-9]+[.][0-9]+[.][0-9]+' | head -n1 || true)"
            if [[ -z "$explicit" ]]; then
              explicit="$(grep -oE 'version:[[:space:]]*[0-9]+[.][0-9]+[.][0-9]+' "$workflow" \
                | grep -oE '[0-9]+[.][0-9]+[.][0-9]+' | head -n1 || true)"
            fi
            [[ -n "$explicit" ]] && break
          fi
        done

        if [[ -f build.zig.zon ]]; then
          minimum="$(sed -nE \
            's/.*minimum_zig_version[[:space:]]*=[[:space:]]*"([0-9]+[.][0-9]+[.][0-9]+)".*/\1/p' \
            build.zig.zon | head -n1)"
        fi

        if [[ -n "$explicit" ]]; then
          version="$explicit"
        elif [[ -n "$minimum" ]]; then
          version="$minimum"
        else
          commit_date="$(git show -s --format=%cs "$commit")"
          if [[ "$commit_date" < 2022-05-29 ]]; then
            version=0.9.1
          elif [[ "$commit_date" < 2022-08-01 ]]; then
            version=0.10.0-dev.2859
          elif [[ "$commit_date" < 2023-01-01 ]]; then
            version=0.10.0-dev.3685
          elif [[ "$commit_date" < 2023-08-01 ]]; then
            # The selected April 2023 pre-pin commits followed Zig master.
            # They use the new multi-object for-loop/build APIs while still
            # relying on builtins removed before the stable 0.11 release.
            version=0.11.0-dev.2563
          else
            version=0.11.0
          fi
        fi

        # Several March/April 2025 migration commits intentionally tested Zig
        # master while their package manifest still advertised the 0.13 floor.
        if [[ "$minimum" == 0.13.* ]]; then
          for workflow in .github/workflows/ci.yml .github/workflows/build.yml; do
            if [[ -f "$workflow" ]] && \
               grep -Eq '^[[:space:]]*ZIG_VERSION:[[:space:]]*master' "$workflow"; then
              version=0.14.0
              break
            fi
          done
        fi

        case "$version" in
          0.9.*) version=0.9.1 ;;
          0.10.0-dev.2859*) version=0.10.0-dev.2859 ;;
          0.10.0-dev.3685*) version=0.10.0-dev.3685 ;;
          0.10.*) version=0.10.1 ;;
          0.11.0-dev.2563*) version=0.11.0-dev.2563 ;;
          0.11.*) version=0.11.0 ;;
          0.12.*) version=0.12.0 ;;
          0.13.*) version=0.13.0 ;;
          0.14.0) ;;
          0.14.*) version=0.14.1 ;;
          0.15.*) version=0.15.1 ;;
          *)
            echo "cannot map MicroZig commit $commit to a supported Zig release" >&2
            exit 20
            ;;
        esac

        mkdir -p "$(dirname "$output")"
        printf '%s\n' "$version" >"$output"
        echo "[microzig] selected Zig $version for $commit"
        """
    ).strip()


def _dependency_cache_script() -> str:
    return dedent(
        r"""
        #!/usr/bin/env bash
        set -euo pipefail

        scratch="$(mktemp -d)"
        trap 'rm -rf "$scratch"' EXIT

        fetch_archive() {
          local zig_version="$1"
          local url="$2"
          local expected="$3"
          local suffix="$4"
          local archive="$scratch/archive.$suffix"
          curl --fail --location --retry 5 --retry-delay 2 \
            "$url" --output "$archive"
          actual="$(HWE_ZIG_VERSION="$zig_version" zig fetch "$archive")"
          test "$actual" = "$expected"
          rm -f "$archive"
        }

        fetch_tree() {
          local zig_version="$1"
          local owner="$2"
          local repo="$3"
          local commit="$4"
          local expected="$5"
          local archive="$scratch/source.tar.gz"
          local source_dir="$scratch/source"
          rm -rf "$source_dir"
          mkdir -p "$source_dir"
          curl --fail --location --retry 5 --retry-delay 2 \
            "https://codeload.github.com/$owner/$repo/tar.gz/$commit" \
            --output "$archive"
          tar -xzf "$archive" --strip-components=1 -C "$source_dir"
          actual="$(HWE_ZIG_VERSION="$zig_version" zig fetch "$source_dir")"
          test "$actual" = "$expected"
          rm -f "$archive"
        }

        fetch_archive 0.13.0 \
          https://github.com/mattnite/zig-build-libxml2/archive/fab68b5fb06704ef4bdaa221726493a4b6af04b5.tar.gz \
          122084531ab8ba877a0178fb177a61f6dc9bed56bdcdfb11ad362f352680c04d84cb \
          tar.gz

        fetch_tree 0.14.0 mattnite zig-build-libxml2 \
          ab99b56cc3709d2008ebc005b096d85d2a03b462 \
          N-V-__8AAF9angBT74NozogdqB-2vLldsWLcNYJD2TW9xSyF
        # The historical mattnite fork is gone, but this exact commit remains
        # in its upstream repository and hashes to the manifest identity.
        fetch_tree 0.14.0 vrischmann zig-sqlite \
          4e554ab43095859e153a5652667fd8a4d697b223 \
          sqlite-3.47.2-AAAAACdIpQC782FmpW8DylXC9FX3DNs91fjcoffHjlfZ

        fetch_tree 0.15.1 mattnite zig-build-libxml2 \
          5474281ad4d173ed298ee789c7dce4f5edb78e10 \
          libxml2-0.0.0-Kr0Y1Ac4ngAiRuFTS2qMO9j-KZsD0PKFKKXoZjynTHLq
        fetch_tree 0.15.1 vrischmann zig-sqlite \
          812e0b51a11812c8ed712462e13c3743fb85f7e9 \
          sqlite-3.48.0-F2R_a52ODgBD8xSs3fcLI3I3Axy3eZ2HmT2V3Giy9ETV
        fetch_archive 0.15.1 \
          https://www.sqlite.org/2025/sqlite-amalgamation-3490200.zip \
          N-V-__8AAH-mpwB7g3MnqYU-ooUBF1t99RP27dZ9addtMVXD \
          zip
        fetch_tree 0.15.1 MasterQ32 zig-args \
          8ae26b44a884ff20dca98ee84c098e8f8e94902f \
          args-0.0.0-CiLiqojRAACGzDRO7A9dw7kWSchNk29caJZkXuMCb0Cn
        fetch_tree 0.15.1 mattnite zig-ihex \
          9deb291104ecd7dcaab0db27bf05252764600947 \
          ihex-0.1.0-1POu25EyAADaasaxKmaex5A6D_4cohzZkOW4qpn_mav0
        fetch_tree 0.15.1 allyourcodebase sqlite3 \
          8f840560eae88ab66668c6827c64ffbd0d74ef37 \
          sqlite3-3.51.0-DMxLWssOAABZ8cAvU_LfBIbp0kZjm824PU8sSLXpEDdr
        fetch_archive 0.15.1 \
          https://sqlite.org/2025/sqlite-amalgamation-3510000.zip \
          N-V-__8AALNYqgDpBBECZ3Jn_VpVGjX4xX7uTSZg00tYjmy3 \
          zip
        fetch_tree 0.15.1 karlseguin zqlite.zig \
          b44ed5cdc64859b08446c246f307e65ebe2b2d9c \
          zqlite-0.0.0-RWLaY_y_mADh2LdbDrG_2HT2dBAcsAR8Jig_7-dOJd0B
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[microzig zig-toolchain-history] prepare {base_commit}"
        test -f build.zig
        zig version
        # Keep the repository-level default deterministic across historical
        # build-language epochs.  Some 0.11-era manifests fetch an old Git
        # dependency even for `zig build --help`; a case-owned prepare_script
        # performs the affected package's complete dependency resolution and
        # compilation.  Record the available build entry points here without
        # forcing network-dependent package evaluation in every baseline.
        {{
          test -f build.zig
          find . -maxdepth 3 -name build.zig -print | sort >/tmp/microzig-build-files.txt
        }}
        """
    ).strip()


class MicroZigImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                "RUN apt-get -o Acquire::Check-Date=false update && "
                "apt-get install -y --no-install-recommends "
                + _base_os_packages()
                + " && rm -rf /var/lib/apt/lists/*",
                "COPY install-zig-history.sh /usr/local/sbin/install-zig-history",
                "RUN chmod 0755 /usr/local/sbin/install-zig-history && "
                "/usr/local/sbin/install-zig-history && "
                "rm -f /usr/local/sbin/install-zig-history",
                "COPY install-zig-legacy-nightlies.sh "
                "/usr/local/sbin/install-zig-legacy-nightlies",
                "RUN chmod 0755 /usr/local/sbin/install-zig-legacy-nightlies && "
                "/usr/local/sbin/install-zig-legacy-nightlies && "
                "rm -f /usr/local/sbin/install-zig-legacy-nightlies",
                "COPY zig-router.sh /usr/local/bin/zig",
                "COPY select-microzig-zig.sh /usr/local/bin/hwe-select-zig",
                "RUN chmod 0755 /usr/local/bin/zig /usr/local/bin/hwe-select-zig && "
                "HWE_ZIG_VERSION=0.9.1 zig version && "
                "HWE_ZIG_VERSION=0.10.0-dev.2859 zig version && "
                "HWE_ZIG_VERSION=0.10.0-dev.3685 zig version && "
                "HWE_ZIG_VERSION=0.11.0-dev.2563 zig version && "
                "HWE_ZIG_VERSION=0.15.1 zig version",
                "COPY cache-microzig-dependencies.sh "
                "/usr/local/sbin/cache-microzig-dependencies",
                "RUN chmod 0755 /usr/local/sbin/cache-microzig-dependencies && "
                "/usr/local/sbin/cache-microzig-dependencies && "
                "rm -f /usr/local/sbin/cache-microzig-dependencies",
                f"RUN mkdir -p /workspace && git clone https://github.com/{REPO}.git {self.workdir} && "
                f"test \"$(git -C {self.workdir} rev-list --count HEAD)\" -gt 500",
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [
            FileSpec("install-zig-history.sh", _zig_bootstrap_script() + "\n"),
            FileSpec(
                "install-zig-legacy-nightlies.sh",
                _zig_legacy_nightly_script() + "\n",
            ),
            FileSpec("zig-router.sh", _zig_router_script() + "\n"),
            FileSpec("select-microzig-zig.sh", _zig_selector_script() + "\n"),
            FileSpec(
                "cache-microzig-dependencies.sh",
                _dependency_cache_script() + "\n",
            ),
        ]


class MicroZigImageDefault(ImageDefault):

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
                self.checkout_source_script(),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]

    def checkout_source_script(self) -> str:
        return dedent(
            f"""
            #!/usr/bin/env bash
            set -euo pipefail

            cd {self.workdir}
            git checkout --force {self.task.base_commit}
            hwe-select-zig {self.task.base_commit} /opt/repoenv/zig-version.txt

            rm -rf .git
            git init
            git config user.email setup@local.invalid
            git config user.name env-builder
            git add -A -- .
            git commit -m "source baseline snapshot"
            """
        ).strip()


class MicroZigTemplate(RepoTemplate):
    repo = REPO
    language = "zig"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return MicroZigImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return MicroZigImageDefault(self.get_profile(profile_name), task)


template = MicroZigTemplate()
