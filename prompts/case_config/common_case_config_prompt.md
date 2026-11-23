# HWE Case-Configuration Worker

Use `$repo-template` for the single case appended to this prompt.
Work under the OriGent repository root (`<project-root>`).

Before acting, read these files completely:

```text
skills/repo-template/SKILL.md
skills/repo-template/references/project-context.md
skills/repo-template/references/case-validation-contract.md
```

The case-validation contract is authoritative for artifact ownership, script
rules, result fields, result enums, status meanings, the four required stages,
and acceptance. The repository addendum following this prompt supplies only
repository-specific guidance.

## Scope

Configure and validate exactly the supplied case. Do not process another PR,
modify shared repository maps, change the repository template, or start a
repository-wide batch. If the case reveals a durable template problem, record
`repo_template_needs_update` in `result.json` with concrete evidence.

Use only the paths and names supplied under `Current Case`. Keep all case
artifacts under its `artifact_dir` and use its `build_context_dir` and
case-owned image name. Validation runs through the supplied local executor.

## Repository Exploration

Treat `paths.normalized_repo_clone` as a shared Git object store. Do not change
its checkout, initialize submodules in it, or write build outputs there. Prefer
`git show`, `git grep`, and `git ls-tree` against `base_sha` when a checkout is
unnecessary.

When exploration requires a checked-out tree, create at most one
detached worktree at the exact `paths.exploration_worktree` supplied under
`Current Case`:

```bash
git -C <normalized_repo_clone> worktree add --detach \
  <exploration_worktree> <base_sha>
```

Use the exploration worktree for source inspection only. Do not run compilers,
build systems, package managers, test runners, simulators, or Docker on the
host. Put every build and test command in `prepare_script.sh`, `test.sh`, or
`regression.sh`, and execute them only through the supplied local executor.

Do not create another worktree, repository clone, archive copy, or temporary
checkout elsewhere. Before writing `result.json`, remove the exact exploration
worktree with:

```bash
git -C <normalized_repo_clone> worktree remove --force \
  <exploration_worktree>
```

The outer runner performs the same exact-path cleanup after normal completion,
failure, or timeout. Do not run broad worktree pruning or delete paths owned by
another case. The exploration worktree is never validation evidence; prepared
image construction and the four fresh containers remain authoritative.

## Required Work

1. Inspect `case.json`, `gold.patch`, the selected base commit, the repository
   template, its available profiles, and the repository addendum.
2. Select one existing profile. Do not invent a profile inside a case.
3. Write a complete `prepare_script.sh`. It must prepare the checked-out base
   commit for both tests and satisfy the contract.
4. Write exactly two persisted test scripts:

   ```text
   test.sh
   regression.sh
   ```

   Each script must be self-contained and create temporary testbench or
   stimulus files internally. Do not persist auxiliary test files. Choose an
   exact target-failure signature and target-pass signature emitted by the
   dynamic test.
5. Invoke the local executor once with the values supplied under `Current Case`:

   ```bash
   python3 scripts/run_hwe_case_local.py \
     --project-root <project-root> \
     --artifact-dir <artifact-dir> \
     --template <repo-template-import-path> \
     --profile <profile> \
     --base-commit <base-sha> \
     --image-name <case-owned-image> \
     --build-context-dir <build-context-dir> \
     --base-test-signature '<exact target-failure signature>' \
     --gold-test-signature '<exact target-pass signature>' \
     --output-json <artifact-dir>/logs/local_execution.json
   ```

   The executor renders and verifies `meta.json`, builds the prepared image
   with local Docker, and runs the four stages in four fresh containers with
   `8 CPU`, `64Gi` memory, a 2,048-PID limit, host networking, and the template
   workdir. Prepared-image build steps use the same 2,048-process limit.
6. Inspect `local_execution.json` and every referenced log. A nonzero executor
   exit means the case did not pass; do not replace its result with a claimed
   success.
7. Write the complete contract-shaped JSON object to `result.json`. Copy the
   prepared image, runtime, workdir, results, signatures, and log paths from
   the executor output. Use `success` only when `accepted` is true.

## Validation Discipline

- A nonzero base test is `fail` only when the intended target assertion or
  signature is present. Compilation errors, missing dependencies, patch
  failures, and infrastructure errors are not successful fail-to-pass signals.
- `regression.sh` must exercise meaningful related behavior and pass on both
  states. It cannot be a no-op or a renamed copy of `test.sh`.
- Compilation and elaboration may support a dynamic test, but `test.sh` must
  observe the behavior changed by the patch.
- Do not overfit `test.sh` to the gold implementation. Exact warning or error
  text, exception class names, diagnostic formatting, generated symbol names,
  and similar details may be required only when the PR, related issue, public
  API, or specification makes that exact detail part of the behavior. Otherwise
  check the category, trigger, and semantic content while still rejecting
  unrelated failures.
- Test outcomes must come from compilation, simulation, formal verification,
  or software execution. Do not decide from source text, `git diff`,
  `git status`, task metadata, or patch contents.
- The same prepared image must be the source of every fresh validation
  container. Do not reuse a container after applying a patch.
- Do not fetch the PR head as a replacement for an unusable supplied patch.
- Do not print credentials or secret environment values.

When blocked, still write `result.json` with every required field, unused stage
results set to `not_run`, and an evidence-backed `failure` object using the
contract enums.

Your final response must contain only the same JSON object written to
`result.json`, without Markdown.
