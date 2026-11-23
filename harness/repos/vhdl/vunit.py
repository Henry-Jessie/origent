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


REPO = "VUnit/vunit"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = "ubuntu:24.04"
PYTHON_VERSION = "3.10.18"
PYTHON_ARCHIVE = f"Python-{PYTHON_VERSION}.tgz"
PYTHON_SHA256 = "1b19ab802518eb36a851f5ddef571862c7a31ece533109a99df6d5af0a1ceb99"
GHDL_VERSION = "6.0.0"
GHDL_ARCHIVE = f"ghdl-mcode-{GHDL_VERSION}-ubuntu24.04-x86_64.tar.gz"
GHDL_SHA256 = "30d6a977b8456d140bbafecbbe64b1947a3d92eeae8f5e6d9f528a174f9566e7"
PROFILES = {
    "py310-ghdl6": Profile(
        name="py310-ghdl6",
        image_name="hwe-vunit-py310-ghdl6:v1",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _base_os_packages() -> str:
    return (
        "git ca-certificates bash curl wget jq patch diffutils "
        "xz-utils unzip zip tar gzip bzip2 file findutils "
        "make gcc g++ pkg-config procps less "
        "iverilog verilator "
        "libbz2-dev libffi-dev libgdbm-dev liblzma-dev libncursesw5-dev "
        "libreadline-dev libsqlite3-dev libssl-dev tk-dev uuid-dev zlib1g-dev"
    )


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            PIP_DISABLE_PIP_VERSION_CHECK=1 \
            PIP_ROOT_USER_ACTION=ignore \
            PYTHONUNBUFFERED=1 \
            PATH=/opt/vunit-tools/bin:/opt/python310/bin:/opt/ghdl/bin:$PATH
        """
    ).strip()


def _toolchain_install() -> str:
    python_url = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/{PYTHON_ARCHIVE}"
    ghdl_url = (
        "https://github.com/ghdl/ghdl/releases/download/"
        f"v{GHDL_VERSION}/{GHDL_ARCHIVE}"
    )
    return dedent(
        f"""
        RUN wget -q {python_url} -O /tmp/{PYTHON_ARCHIVE} && \
            echo "{PYTHON_SHA256}  /tmp/{PYTHON_ARCHIVE}" | sha256sum -c - && \
            mkdir -p /tmp/python-src && \
            tar -xzf /tmp/{PYTHON_ARCHIVE} -C /tmp/python-src --strip-components=1 && \
            cd /tmp/python-src && \
            ./configure --prefix=/opt/python310 --enable-shared --with-ensurepip=install && \
            make -j8 && \
            make install && \
            ln -sf python3.10 /opt/python310/bin/python && \
            ln -sf python3.10 /opt/python310/bin/python3 && \
            ln -sf pip3.10 /opt/python310/bin/pip && \
            echo /opt/python310/lib > /etc/ld.so.conf.d/python310.conf && \
            ldconfig && \
            cd / && \
            rm -rf /tmp/python-src /tmp/{PYTHON_ARCHIVE} && \
            wget -q {ghdl_url} -O /tmp/{GHDL_ARCHIVE} && \
            echo "{GHDL_SHA256}  /tmp/{GHDL_ARCHIVE}" | sha256sum -c - && \
            mkdir -p /opt/ghdl && \
            tar -xzf /tmp/{GHDL_ARCHIVE} -C /opt/ghdl --strip-components=1 && \
            rm -f /tmp/{GHDL_ARCHIVE} && \
            python -m pip install --upgrade 'pip<26' 'setuptools<76' wheel 'pytest<9'
        """
    ).strip()


def _toolchain_probe() -> str:
    return dedent(
        """
        RUN git --version && \
            python --version && \
            python -c 'import inspect; assert hasattr(inspect, "getargspec")' && \
            python -m pip --version && \
            ghdl --version && \
            iverilog -V && \
            verilator --version
        """
    ).strip()


def _ghdl_compat_wrapper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail

        if [[ "${1:-}" == "--version" ]]; then
          /opt/ghdl/bin/ghdl "$@" | sed 's/mcode JIT code generator/mcode code generator/'
        elif [[ "${1:-}" == "-a" || "${1:-}" == "--analyze" ]]; then
          source_file="${@: -1}"
          exec /opt/ghdl/bin/ghdl "${@:1:$#-1}" -frelaxed-rules "$source_file"
        elif [[ "${1:-}" == "--elab-run" ]]; then
          args=("$@")
          insert_at=1
          expect_value=0
          for ((index = 1; index < ${#args[@]}; index++)); do
            arg="${args[index]}"
            if (( expect_value )); then
              expect_value=0
              insert_at=$((index + 1))
              continue
            fi
            case "$arg" in
              -o|--std|--work|--workdir|-P)
                expect_value=1
                insert_at=$((index + 1))
                ;;
              -* )
                insert_at=$((index + 1))
                ;;
              *)
                insert_at=$index
                break
                ;;
            esac
          done
          exec /opt/ghdl/bin/ghdl \
            "${args[@]:0:insert_at}" -frelaxed-rules \
            "${args[@]:insert_at}"
        else
          exec /opt/ghdl/bin/ghdl "$@"
        fi
        """
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[VUnit] prepare {base_commit}"
        python --version
        ghdl --version
        if [[ ! -f pyproject.toml ]]; then
          python -m pip install --upgrade 'pip<22' 'setuptools==44.1.1'
        elif grep -Eq '^license[[:space:]]*=[[:space:]]*"' pyproject.toml; then
          python -m pip install --upgrade 'setuptools>=77,<82'
        elif grep -q setuptools_scm pyproject.toml; then
          python -m pip install 'setuptools_scm<3'
        fi
        python -m pip install --no-build-isolation -e .
        python -c 'import vunit; print(vunit.__file__)'
        python examples/vhdl/run/run.py --list
        """
    ).strip()


def _checkout_source_script(base_commit: str) -> str:
    return dedent(
        f"""
        cd {WORKDIR}
        git checkout --force {base_commit}

        git ls-tree -r HEAD | awk '$2 == "commit" {{print $3 "\\t" $4}}' \
          > /tmp/vunit-gitlinks.tsv
        rm -rf .git
        git init
        git config user.email setup@local.invalid
        git config user.name env-builder
        git remote add origin https://github.com/{REPO}.git
        git add -A -- .
        while IFS=$'\\t' read -r object path; do
          if [[ -n "$object" && -n "$path" ]]; then
            git update-index --add --cacheinfo "160000,$object,$path"
          fi
        done < /tmp/vunit-gitlinks.tsv
        rm -f /tmp/vunit-gitlinks.tsv
        git commit -m "source baseline snapshot"
        """
    ).strip()


class VunitImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_os_packages()} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                _toolchain_install(),
                (
                    "COPY ghdl-wrapper.sh /opt/vunit-tools/bin/ghdl\n"
                    "RUN chmod 0755 /opt/vunit-tools/bin/ghdl"
                ),
                _toolchain_probe(),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir}"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [FileSpec("ghdl-wrapper.sh", _ghdl_compat_wrapper() + "\n")]


class VunitImageDefault(ImageDefault):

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
                "#!/usr/bin/env bash\nset -euo pipefail\n\n"
                + _checkout_source_script(self.task.base_commit),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class VunitTemplate(RepoTemplate):
    repo = REPO
    language = "vhdl"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return VunitImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return VunitImageDefault(self.get_profile(profile_name), task)


template = VunitTemplate()
