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


REPO = "ferrandi/PandA-bambu"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"

# PandA's selected compiler matrix spans GCC 4.9--8 and Clang 4/12/13/16.  The
# selected bases cross a durable August 2023 boundary: older configure scripts
# permit a C++11 fallback and retain Boost filesystem libraries, while newer
# scripts require C++17 and use the STL filesystem migration.  Both epochs share
# the same Bionic dependency image; the profile selects the host compiler.
BASE_IMAGE = "bambuhls/dev:bionic-23.04"
PROFILES = {
    "gcc7-bionic-legacy": Profile(
        name="gcc7-bionic-legacy",
        image_name="hwe-panda-bambu-gcc7-bionic-legacy:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
    "gcc8-bionic-modern": Profile(
        name="gcc8-bionic-modern",
        image_name="hwe-panda-bambu-gcc8-bionic-modern:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \\
            GIT_TERMINAL_PROMPT=0 \\
            CC=gcc \\
            CXX=g++ \\
            LC_ALL=C
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \\
            gcc --version && \\
            g++ --version && \\
            autoconf --version && \\
            automake --version && \\
            bison --version && \\
            flex --version && \\
            make --version && \\
            python3 --version && \\
            perl -MFindBin -e 'print "FindBin available\\n"' && \\
            iverilog -V && \\
            verilator --version
        """
    ).strip()


def _profile_setup_script(base_commit: str, profile_name: str) -> str:
    # Build the installed Bambu executable.  Do not enable optional FloPoCo or
    # GLPK integrations: repository cases exercise the C/C++ HLS frontend and
    # Verilator/Icarus routes, and these options introduce large unrelated
    # toolchains.  The script is intentionally a profile default; a case may
    # provide a complete replacement prepare_script when its commit needs one.
    return dedent(
        f"""
        echo "[PandA-bambu] prepare {base_commit}"
        make -f Makefile.init
        mkdir -p obj
        cd obj
        ../configure --prefix=/opt/panda \\
          --enable-opt --enable-release --disable-flopoco \\
          CC={"gcc-8" if profile_name == "gcc8-bionic-modern" else "gcc"} \\
          CXX={"g++-8" if profile_name == "gcc8-bionic-modern" else "g++"} \\
          CXXFLAGS="-include map"
        make -j"${{J:-8}}"
        make install
        test -x ./src/bambu
        test -x /opt/panda/bin/bambu
        """
    ).strip()


def _compiler_probe() -> str:
    return dedent(
        """
        RUN gcc-4.9 --version && \\
            gcc-8 --version && \\
            clang-4.0 --version && \\
            clang-12 --version && \\
            clang-13 --version && \\
            clang-16 --version
        """
    ).strip()


class PandaBambuImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM bambuhls/verilator:bionic-23.10 AS verilator",
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    "    apt-get install -y --no-install-recommends \\\n"
                    "      bc iverilog jq patch perl libfl-dev \\\n"
                    "      libltdl-dev libtinfo5 && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                "COPY --from=verilator /opt/verilator /opt/verilator",
                "ENV PATH=/opt/verilator/bin:$PATH",
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone --no-single-branch https://github.com/{REPO}.git {WORKDIR} && \\\n"
                    f"    git -C {WORKDIR} fetch --no-tags origin \\\n"
                    "      '+refs/pull/*/head:refs/remotes/origin/pull/*/head'"
                ),
                (
                    f"RUN bash {WORKDIR}/.devcontainer/library-scripts/compiler-download.sh \\\n"
                    "      / 'gcc-4.9,gcc-8,clang-4,clang-12,clang-13,clang-16' '' && \\\n"
                    f"    bash {WORKDIR}/.devcontainer/library-scripts/compiler-setup.sh"
                ),
                _compiler_probe(),
                f"WORKDIR {WORKDIR}",
                'CMD ["/bin/bash"]',
            ]
        )


class PandaBambuImageDefault(ImageDefault):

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
            self.task.base_commit, self.profile.name
        )
        checkout = dedent(
            f"""
            # Checkout support is kept in the repository image, while all
            # commit-specific setup remains in this case-owned preparation.
            cd {WORKDIR}
            git checkout --force {self.task.base_commit}
            # The prepared snapshot is template-owned even when a case supplies
            # a complete replacement preparation script.
            git config user.email setup@local.invalid
            git config user.name env-builder
            if [[ -f .gitmodules ]]; then
              git submodule sync --recursive
              for submodule_path in ext/pugixml ext/abseil/abseil-cpp; do
                if git ls-files --stage "$submodule_path" | grep -q '^160000 '; then
                  git submodule update --init --recursive "$submodule_path"
                fi
              done
            fi
            # A few early headers rely on a transitive <map> include. Keep this
            # compatibility flag active for both profile defaults and complete
            # case-owned preparation replacements.
            export CXXFLAGS="${{CXXFLAGS:-}} -include map"
            # Historical Boost Date_Time and Regex configure macros probe an
            # obsolete `char exit()` declaration. Forced inclusion of <map>
            # exposes the modern stdlib declaration first, so seed only those
            # link checks; both libraries are present in the base image.
            export ac_cv_lib_boost_date_time___exit=yes
            export ac_cv_lib_boost_regex___exit=yes
            """
        ).strip()
        body = "\n\n".join(
            [
                "#!/usr/bin/env bash\nset -euo pipefail\n",
                checkout,
                setup_script.rstrip(),
                prepared_orphan_snapshot_stage(
                    workdir=WORKDIR,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class PandaBambuTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return PandaBambuImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return PandaBambuImageDefault(self.get_profile(profile_name), task)


template = PandaBambuTemplate()
