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


REPO = "lowRISC/sonata-system"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
BASE_IMAGE = (
    "nixos/nix:2.24.14@"
    "sha256:4411619b45575be9fb47063c0878e2d9ef86988678b23c01bf3dd1b967d753fc"
)
TOOL_NIXPKGS = "github:NixOS/nixpkgs/f0946fa5f1fb876a9dc2e1850d9d3a4e3f914092"
PROFILES = {
    "nix-flake-verilator": Profile(
        name="nix-flake-verilator",
        image_name="hwe-sonata-system-nix224:v5",
        base_image=BASE_IMAGE,
        workdir=WORKDIR,
    ),
}


def _runtime_env() -> str:
    return dedent(
        """
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            NIXPKGS_ALLOW_UNFREE=1 \
            PYTHONPATH=/root/.nix-profile/lib/python3.12/site-packages
        """
    ).strip()


def _nix_configuration() -> str:
    return (
        "RUN mkdir -p /etc/nix && \\\n"
        "    printf '%s\\n' \\\n"
        "      'experimental-features = nix-command flakes' \\\n"
        "      'accept-flake-config = true' \\\n"
        "      'sandbox = false' \\\n"
        "      'max-jobs = 8' \\\n"
        "      'cores = 8' \\\n"
        "      >> /etc/nix/nix.conf"
    )


def _toolchain_install() -> str:
    # Keep host tools available for small probes and for the commit-local flake;
    # the flake still supplies its pinned compiler/runtime dependencies.
    package_names = [
            "cmake",
            "diffutils",
            "file",
            "fusesoc",
            "gawk",
            "gcc",
            "gnumake",
            "gnused",
            "jq",
            "ninja",
            "patch",
            "perl",
            "pkg-config",
            "python3",
            "python3Packages.anytree",
            "python3Packages.hjson",
            "python3Packages.gitpython",
            "python3Packages.gitdb",
            "python3Packages.mako",
            "python3Packages.markupsafe",
            "python3Packages.pygments",
            "python3Packages.pyyaml",
            "python3Packages.six",
            "python3Packages.smmap",
            "rsync",
            "srecord",
            "unzip",
            "verilator",
            "xz",
            "zip",
    ]
    packages = " ".join(f"{TOOL_NIXPKGS}#{name}" for name in package_names)
    return (
        "RUN nix profile install --extra-experimental-features 'nix-command flakes' "
        + packages
    ).strip()


def _profile_setup_script(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[sonata-system] validate flake and FuseSoC graph for {base_commit}"
        nix flake metadata --accept-flake-config --no-write-lock-file --json \
          > /tmp/sonata-flake-metadata.json
        test -s /tmp/sonata-flake-metadata.json
        rm -f /tmp/sonata-flake-metadata.json
        fusesoc --cores-root=. core list | grep -F 'lowrisc:sonata:system'
        fusesoc --cores-root=. core show lowrisc:sonata:system >/dev/null
        verilator --version
        cmake --version
        python3 --version
        """
    ).strip()


class SonataSystemImageBase(ImageBase):

    def dockerfile(self) -> str:
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                _runtime_env(),
                _nix_configuration(),
                _toolchain_install(),
                (
                    "RUN nix --version && \\\n"
                    "    git --version && \\\n"
                    "    bash --version | head -n 1 && \\\n"
                    "    curl --version | head -n 1"
                ),
                (
                    "RUN mkdir -p /workspace && \\\n"
                    f"    git clone https://github.com/{REPO}.git {self.workdir} && \\\n"
                    f"    git -C {self.workdir} config --local gc.auto 0"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/root/.nix-profile/bin/bash"]',
            ]
        )


class SonataSystemImageDefault(ImageDefault):

    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN bash /home/prepare.sh && rm -f /home/prepare.sh

            WORKDIR {self.workdir}
            CMD ["/root/.nix-profile/bin/bash"]
            """
        ).strip()

    def files(self) -> list[FileSpec]:
        setup_script = self.task.prepare_script.strip() or _profile_setup_script(
            self.task.base_commit
        )
        body = "\n\n".join(
            [
                "#!/usr/bin/env bash\nset -euo pipefail\n\n"
                + checkout_source_stage(
                    workdir=self.workdir,
                    base_commit=self.task.base_commit,
                ),
                setup_script.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class SonataSystemTemplate(RepoTemplate):
    repo = REPO
    language = "cpp"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return SonataSystemImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return SonataSystemImageDefault(self.get_profile(profile_name), task)


template = SonataSystemTemplate()
