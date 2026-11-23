from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shlex


@dataclass(frozen=True)
class FileSpec:
    path: str
    content: str


@dataclass(frozen=True)
class PreparedTaskSpec:
    base_commit: str
    prepare_script: str = ""


@dataclass(frozen=True)
class Profile:
    name: str
    image_name: str
    base_image: str
    workdir: str


class ImageContext:
    profile: Profile

    def __init__(self, profile: Profile) -> None:
        self.profile = profile

    @property
    def image_name(self) -> str:
        return self.profile.image_name

    @property
    def base_image(self) -> str:
        return self.profile.base_image

    @property
    def workdir(self) -> str:
        return self.profile.workdir

    def dockerfile(self) -> str:
        raise NotImplementedError

    def files(self) -> list[FileSpec]:
        return []

    def write_context(self, output_dir: Path) -> None:
        output_dir.mkdir(parents=True, exist_ok=True)
        self._write(output_dir / "Dockerfile", self.dockerfile())
        for spec in self.files():
            self._write(output_dir / spec.path, spec.content)

    @staticmethod
    def _write(path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.rstrip() + "\n", encoding="utf-8", newline="\n")


class ImageBase(ImageContext):
    pass


class ImageDefault(ImageContext):
    task: PreparedTaskSpec

    def __init__(self, profile: Profile, task: PreparedTaskSpec) -> None:
        super().__init__(profile)
        self.task = task


class RepoTemplate:
    repo: str
    language: str

    def profiles(self) -> dict[str, Profile]:
        raise NotImplementedError

    def get_profile(self, name: str) -> Profile:
        profiles = self.profiles()
        if name not in profiles:
            available = ", ".join(sorted(profiles))
            raise KeyError(f"unknown profile {name!r}; available: {available}")
        return profiles[name]

    def image_base(self, profile_name: str) -> ImageBase:
        raise NotImplementedError

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        raise NotImplementedError


def lowercase_repo_workdir(repo: str) -> str:
    if "/" not in repo:
        raise ValueError(f"expected owner/repo, got {repo!r}")
    return "/workspace/" + repo.split("/", 1)[1].lower()


def checkout_source_stage(
    *,
    workdir: str,
    base_commit: str,
) -> str:
    return f"""
cd {shlex.quote(workdir)}
git checkout --force {shlex.quote(base_commit)}

rm -rf .git
git init
git config user.email setup@local.invalid
git config user.name env-builder
git add -A -- .
git commit -m "source baseline snapshot"
""".strip()


def prepared_snapshot_stage(
    *,
    workdir: str,
    base_commit_path: str = "/opt/repoenv/base_commit.txt",
) -> str:
    return f"""
mkdir -p {shlex.quote(str(Path(base_commit_path).parent))}
cd {shlex.quote(workdir)}
git add -A -- .
git commit --allow-empty -m "prepared baseline snapshot"
git rev-parse HEAD > {shlex.quote(base_commit_path)}
echo "[prepare] baseline snapshot: $(cat {shlex.quote(base_commit_path)})"
""".strip()


def prepared_orphan_snapshot_stage(
    *,
    workdir: str,
    base_commit_path: str = "/opt/repoenv/base_commit.txt",
) -> str:
    """Create a single-commit orphan baseline snapshot and purge upstream Git history.

    Used by repositories whose preparation stage requires `.git`/`.gitmodules`
    for submodule initialization before stripping all future commits from the
    superproject object store.
    """
    return f"""
mkdir -p {shlex.quote(str(Path(base_commit_path).parent))}
cd {shlex.quote(workdir)}
git checkout --orphan _origent_baseline
git for-each-ref --format='%(refname)' | while read -r _ref; do
  git update-ref -d "$_ref"
done
git config user.email setup@local.invalid
git config user.name env-builder
git config gc.auto 0
git add -A -- .
git commit --quiet --allow-empty -m "prepared baseline snapshot"
git branch -M main
rm -rf .git/logs .git/ORIG_HEAD .git/FETCH_HEAD
git reflog expire --expire=all --all
git gc --quiet --prune=now
git rev-parse HEAD > {shlex.quote(base_commit_path)}
echo "[prepare] baseline snapshot: $(cat {shlex.quote(base_commit_path)})"
""".strip()
