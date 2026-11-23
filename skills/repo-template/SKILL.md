---
name: repo-template
description: Design, implement, and readiness-validate HWE-Bench SFT repository profiles and repo-specific case-configuration prompts in the execution workspace. Use when Codex needs to inspect selected HWE candidate commits and dependency epochs; create or update harness/repos language repo_slug Python templates; render and build repository-level profile images with local Docker; run Stage A direct probes; author repository-specific test guidance; or run a 20-candidate Stage B repository-readiness batch. Do not use this skill to launch full-repository case generation or multi-repository production batches.
---

# HWE-Bench SFT Repository Templates

## Start Here

Work from the OriGent repository root (`<project-root>`). Before changing files or launching builds, read these references completely:

```text
references/project-context.md
references/repo-template-workflow.md
references/case-validation-contract.md
```

Use the task-local repository, clone, candidate JSONL, and output paths supplied by
`prompts/profile_generation/generate_repo_profile.md`. Verify those paths live before
reporting or acting on them.

## Core Rules

- Keep one template per repository at
  `harness/repos/<language>/<repo_slug>.py`.
- Require `language` and `repo_slug` to match `^[a-z_][a-z0-9_]*$`; create
  `harness/repos/<language>/__init__.py` for a new language package.
- Reuse `harness/repos/common.py` and the existing
  `Profile`/`ImageBase`/`ImageDefault`/`RepoTemplate` structure.
- Put checkout support, durable toolchains, system dependencies, stable runtime
  environment, and profile-default preparation in the repository template.
- Let the Docker client configuration supply HTTP(S) proxy variables to builds and
  fresh containers. Do not persist a proxy endpoint in repository Dockerfiles.
  JVM profiles may derive temporary Java proxy properties from those variables
  while building prepared images.
- Put commit-specific preparation in the case-owned `prepare_script`. Keep
  per-case preparation, test commands, patch application, retries, and selection
  policy out of the repository template.
- Derive profile boundaries from selected candidate commits and real dependency or
  toolchain epochs. Do not assume a fixed profile count.
- Select the smallest useful subset from the admitted HWE reference pool documented
  in `references/project-context.md`. Read only the selected files and record why
  they match the target repository.
- Initialize submodules only for profiles or commits that require them.
- Build repository profiles with server-local rootless Docker and
  `docker build --network host`; use the template workdir for command execution.
- Run every Stage A probe and Case stage in a fresh local container. Use
  `8 CPU / 64Gi` for prepared case containers.
- Do not print or store API keys, tokens, or secret environment values.

### Case-Worker Repository Exploration

When this Skill is invoked by the HWE Case-Configuration Worker, treat the
normalized clone as a shared Git object store and do not change its checkout.
Use `git show`, `git grep`, or `git ls-tree` when they are sufficient. If a real
checkout is required, create only the detached case-scoped worktree supplied in
`Current Case.paths.exploration_worktree`; do not create additional worktrees,
clones, archive copies, or temporary checkouts. Remove that exact worktree before
writing `result.json`. The outer runner owns final exact-path cleanup after
success, failure, or timeout. Host exploration never replaces prepared-image and
fresh-container validation.

## Required Workflow

1. Verify the task-local paths, Python-safe module names, selected candidate rows,
   and requested base commits against the normalized clone at
   `repo/<owner>__<repo>`.
2. Inspect target build metadata, select the relevant admitted HWE references, and
   inspect old, middle, and recent candidates when the selected history spans
   multiple dependency epochs.
3. Implement the repository template and render every proposed profile.
4. Build repository-level profile images locally, then verify workdir, history,
   toolchains, dependencies, and image identity in fresh containers.
5. Run Stage A direct probes on 2-4 representative candidates in fresh containers.
6. Write the repository-specific case prompt at
   `prompts/case_config/<repo_slug>_case_config_prompt.md`.
7. Select a fixed, time- and profile-stratified Stage B set of 20 candidates, or all
   candidates when fewer than 20 exist. Run generation at the repository concurrency
   planned for production, mechanical acceptance, and independent local-Docker
   reverify.
8. Admit the repository only after Stage B has at least three independently
   reverified successes in total, every proposed profile has at least one, and no
   unresolved template, systematic infrastructure, or concurrency failure remains.
   Report exact profiles, contexts, images, Stage A evidence, Stage B outcomes, and
   limitations.

## Validation Boundary

Stage A is an environment and methodology probe performed by the current agent.
Stage B is a bounded 20-candidate readiness batch validating that worker Codex
instances can use the template and repo prompt under planned repository concurrency
to produce valid case artifacts. Neither stage authorizes a full-repository run.

Follow `references/case-validation-contract.md` for artifact ownership, script rules,
the four-stage matrix, result schema, statuses, and acceptance policy.

Report durable repository-level failures by updating the template or repo prompt.
Keep case-specific failures in the case result.
