# HWE Repository Template Workflow

## Contents

- Resolve Task Inputs
- Verify History and Dependency Epochs
- Implement the Repository Template
- Render, Build, and Verify Profiles
- Stage A Direct Probes
- Write the Repository Case Prompt
- Stage B Repository Readiness Batch

## 1. Resolve Task Inputs

Read the task-local values supplied by the unified profile-generation prompt:

```text
repo
repo_slug
language_dir
clone_path
candidate_jsonl
template_output_path
case_prompt_output_path
profile_run_root
codex_home
```

Confirm the repository appears in the selected JSONL and the normalized clone exists.
Filter the candidate rows to the target repository before inspecting dates, commits,
patches, or build metadata.

Inspect the target language, build files, toolchain pins, simulators, and dependency
layouts, then select the smallest useful subset from the admitted HWE reference pool
in `project-context.md`. Read only the selected templates and record why they apply.

Require both `language_dir` and `repo_slug` to match:

```text
^[a-z_][a-z0-9_]*$
```

Create `harness/repos/<language_dir>/__init__.py` when introducing a new language
package. Do not derive an import path directly from a repository name containing
hyphens, dots, or other non-identifier characters.

## 2. Verify History and Dependency Epochs

Check every selected base commit with batched `git cat-file --batch-check`. Summarize:

- selected row and unique base-commit counts;
- minimum and maximum candidate dates;
- build systems, dependency manifests, lockfiles, and toolchain pins;
- test, simulation, formal, and regression entry points;
- submodule requirements;
- old, middle, and recent representative candidates.

Probe separate profiles only for durable incompatibilities. Prefer one profile plus
a complete case-owned `prepare_script` when the base toolchain can support multiple
historical dependency layouts. Do not put dependency installation, generated-code
setup, checkout, or repository preparation in `test.sh` or `regression.sh`.

## 3. Implement the Repository Template

Create:

```text
harness/repos/<language_dir>/<repo_slug>.py
```

Follow `harness/repos/common.py` and the reference templates. Define:

- repository URL and workdir;
- stable runtime environment, without a fixed proxy address or port;
- one `Profile` per verified dependency or toolchain epoch;
- explicit profile names in every render and Case command;
- `ImageBase` for system tools, language tools, the full repository clone, and workdir;
- `ImageDefault` for base-commit checkout, a case-owned `prepare_script` when supplied
  or profile-default preparation otherwise, and the prepared baseline snapshot;
- a `RepoTemplate` instance exposing the profiles and image contexts.

Let `~/.docker/config.json` supply HTTP(S) proxy variables to Docker builds and
fresh containers. JVM templates may translate those variables into temporary Java
proxy properties inside prepared-image construction, before either the case-owned
or profile-default preparation runs. Do not persist the resolved endpoint or the
derived Java options in the image configuration.

Keep the template repository-level. Do not include `test.sh`, `regression.sh`,
case-specific `prepare_script`, case-specific test commands, patch application, retry
policy, or candidate selection.

## 4. Render, Build, and Verify Profiles

Render each base profile:

```bash
python3 scripts/render_repo_template.py \
  --template harness.repos.<language_dir>.<repo_slug>:template \
  --profile <profile> \
  --output-dir <context-dir> \
  --metadata-json <context-dir>/meta.json
```

Verify `Dockerfile` and `meta.json`. Confirm `image_kind`, `image_name`, `workdir`,
and `context_dir` match the requested repository profile. Build the image locally:

```bash
docker build --network host --tag <image-name> <context-dir>
```

Run every probe in a fresh local container with explicit resources:

```bash
docker run --rm --network host --cpus 8 --memory 64g \
  --workdir <template-workdir> <image-name> \
  bash -lc '<probe command>'
```

Confirm:

- `pwd` and Git root match the template workdir;
- full history and selected commits are reachable;
- expected toolchains report their versions;
- default dependency preparation reaches a usable test or simulator entry point;
- the rendered image starts successfully with the template workdir.

## 5. Stage A Direct Probes

Select 2-4 candidates spanning relevant epochs and test styles. Use a fresh local
container for each candidate. For each candidate:

- check out the selected base commit in a fresh session;
- run exploratory commit-specific preparation separately from the proposed test
  scripts;
- identify a focused dynamic verification route;
- confirm a complete `prepare_script` plus credible self-contained `test.sh` and
  `regression.sh` are feasible;
- check whether base fail, base regression pass, gold test pass, and gold regression
  pass are feasible;
- classify durable missing dependencies or toolchains as template issues.

Stage A may use temporary exploratory commands. Do not place case-specific commands
in the repository template.

## 6. Write the Repository Case Prompt

Create:

```text
prompts/case_config/<repo_slug>_case_config_prompt.md
```

Document:

- profile names and selection evidence;
- workdir and repository-level image names;
- build systems, toolchains, simulators, and regression entry points;
- useful focused command patterns;
- known historical and dependency traps;
- commit-specific preparation guidance and the self-contained `test.sh` and
  `regression.sh` requirement;
- the four-stage result matrix;
- case-owned image/container requirements and `8 CPU / 64Gi`;
- a direct reference to the status definitions in the case contract.

Keep the prompt generic to the repository. Refer to the case contract for detailed
schema and status rules; do not duplicate or weaken them. Do not encode one PR's
expected failure or golden implementation.

## 7. Stage B Repository Readiness Batch

Use the HWE Stage B scripts in this order:

```text
scripts/s09_run_hwe_case_config_codex.py
scripts/run_hwe_case_local.py
scripts/filter_hwe_case_acceptance.py
scripts/reverify_hwe_case_local.py
```

Before launching, select a fixed readiness set:

- use 20 candidates when the repository has at least 20, otherwise use all;
- stratify across proposed profiles, dependency and toolchain epochs, candidate
  dates, and verification styles;
- assign at least three candidates to each proposed profile when that many exist;
- persist the exact ordered subset at
  `<profile_run_root>/stage_b/input/selected20.jsonl`.

Do not replace selected candidates after seeing their outcomes merely to improve the
yield. Run generation at the same repository-local concurrency planned for full Case
production. When the repository has a demonstrated simulator, resource, or
serialization limit, use that safe limit and record it.

Run generation, mechanical acceptance, and independent four-container reverify in
that order. Use the task-local account and run-root values:

```bash
python3 scripts/s09_run_hwe_case_config_codex.py \
  --input <profile_run_root>/stage_b/input/selected20.jsonl \
  --output-dir <profile_run_root>/stage_b/generation \
  --case-artifact-root <profile_run_root>/stage_b/case_artifacts \
  --build-context-root <profile_run_root>/stage_b/build_contexts/generation \
  --repo <repo> \
  --codex-home <codex_home> \
  --workers <planned-concurrency> \
  --max-workers-per-repo <planned-repository-concurrency>

python3 scripts/filter_hwe_case_acceptance.py \
  --input <profile_run_root>/stage_b/generation \
  --output-dir <profile_run_root>/stage_b/mechanical

python3 scripts/reverify_hwe_case_local.py \
  --input <profile_run_root>/stage_b/mechanical/mechanical_kept.jsonl \
  --output-dir <profile_run_root>/stage_b/reverify
```

Add repository-specific timeouts only when observed build evidence requires them.

Stage B is complete only when every selected candidate has a terminal generation
result or recorded model-layer error and no selected worker remains pending.
Investigate infrastructure and concurrency failures. After correcting a durable
problem, rerun the affected selected candidates rather than substituting easier
ones. Every `repo_template_needs_update` result must be resolved and its affected
candidate rerun. Evidence-backed `task_quality_issue`, `uncreatable`, and
model-layer errors may remain in the readiness record when they are not systematic
repository failures.

Repository admission requires:

- at least three independently reverified successes across the readiness set;
- at least one independently reverified success for every proposed profile;
- no unresolved repository-template failure;
- no unresolved systematic infrastructure or concurrency failure.

Confirm the worker:

- selects the intended profile;
- supplies a complete case-owned `prepare_script` to the prepared-image renderer;
- renders a case-owned prepared image;
- verifies metadata and resources;
- writes self-contained `test.sh` and `regression.sh`;
- produces all four expected results in fresh local Docker containers;
- writes a complete `result.json`.

Do not treat generation-only results as accepted.

Do not start a full-repository case-generation batch from this workflow.
