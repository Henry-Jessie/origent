# Environment Synthesis Pipeline Guide

This guide walks through the full **OriGent Environment Synthesis Pipeline** — from raw merged pull requests to independently verified, Harbor-ready executable hardware tasks.

```text
Stage 0: PR Diff Fetch & Patch Split     scripts/fetch_pr_diffs.py + scripts/test_patch_rules.py
Stage 1: Clone Selected Repositories     scripts/clone_hwe_selected_repos.py
Stage 2: Repository Profiles (Stage A/B) scripts/run_hwe_repo_profiles_codex.py + render_repo_template.py
Stage 3: Per-PR Case Construction        scripts/s09_run_hwe_case_config_codex.py + run_hwe_case_local.py
Stage 4: Acceptance & Independent Reverify scripts/filter_hwe_case_acceptance.py + reverify_hwe_case_local.py / run_hwe_case_review_pipeline.py
Stage 5: Problem Statements (PSGen)      scripts/collect_hwe_psgen_inputs.py + run_hwe_psgen_codex.py
Stage 6: Harbor Task Export              scripts/export_harbor_tasks.py
```

---

## Prerequisites

- **Python**: >= 3.10 (standard library only for the synthesis pipeline).
- **Docker**: Local Docker daemon with sufficient disk space and container resources (default per-case verification container: `8 CPU`, `64Gi` memory, `2048` PIDs).
- **Git**: With LFS smudge disabled during cloning (`GIT_LFS_SKIP_SMUDGE=1`).
- **Codex CLI** (for automated agent stages 2, 3, and 5): Install `codex` on `PATH` and prepare a `CODEX_HOME` directory containing your credentials/model config plus a copy/symlink of `skills/repo-template/` at `$CODEX_HOME/skills/repo-template`.

> **Proxy note**: Do not hardcode proxy addresses in repository templates. If your host needs a proxy for Docker builds, configure `~/.docker/config.json`; for Git cloning, pass `--proxy` to `clone_hwe_selected_repos.py` or export `HTTP_PROXY`/`HTTPS_PROXY`.

---

## Input Schemas

### 1. Repository Manifest (`selected_repositories.csv`)

See [examples/selected_repositories.example.csv](../examples/selected_repositories.example.csv):

```csv
repo,language,domain
antonblanchard/microwatt,vhdl,RTL design and IP
chipsalliance/chisel,scala,Hardware DSLs and generators
```

Only the `repo` column (`owner/name`) is required by `clone_hwe_selected_repos.py` and `run_hwe_repo_profiles_codex.py`.

### 2. Candidate PR JSONL (`candidates.jsonl`)

See [examples/candidate_input.example.jsonl](../examples/candidate_input.example.jsonl). Each JSON line represents one merged PR:

| Field | Required | Description |
| --- | :---: | --- |
| `repo` | Yes | Repository in `owner/name` form |
| `number` | Yes | Pull request number (integer) |
| `base_sha` | Yes | 40-hex pre-change base commit SHA |
| `seed_language` | Yes (Stage 2) | Primary language directory hint (e.g., `cpp`, `vhdl`, `scala`, `rust`, `python`) |
| `gold_patch` | Yes (Stage 3) | Non-test unified diff (`diff --git ...`) representing the reference fix |
| `title`, `body`, `linked_issues` | Recommended | PR/issue context for test construction and problem-statement authoring |
| `test_patch` | Optional | Split test diff (if the PR modified test files) |
| `case_id` | Optional | Defaults to `<owner>__<repo>-pr-<number>` |

---

## Stage 0: Fetch PR Diffs & Split Gold/Test Patches

If you start from raw GitHub PR metadata (`repo`, `number`, `base_sha`, `head_sha`, `diff_url`), fetch unified diffs and split code vs. test hunks using path heuristics:

```bash
export GITHUB_TOKENS="ghp_xxx,ghp_yyy"   # or pass --tokens /path/to/tokens.txt

python3 scripts/fetch_pr_diffs.py \
  --input inputs/raw_prs.jsonl \
  --output-dir inputs/s05_diffs \
  --workers 16
```

Outputs under `inputs/s05_diffs/`:
- `s05_raw_patches.jsonl`: Valid PR rows populated with `gold_patch`, `test_patch`, changed line counts, and file classifications.
- `s05_dropped.jsonl` / `s05_errors.jsonl` / `s05_summary.json`: Drops (e.g., test-only PRs with empty `gold_patch`), errors, and rule hit statistics.

---

## Stage 1: Clone Target Repositories

Clone full Git histories into `repo/<owner>__<repo>` (with Git LFS payload download disabled and submodules left uninitialized globally):

```bash
python3 scripts/clone_hwe_selected_repos.py \
  --manifest inputs/selections/selected_repositories.csv \
  --repo-root repo \
  --run-dir profile_runs/clone_run \
  --workers 4
```

Pass `--proxy http://<host>:<port>` only if your environment requires an explicit proxy.

---

## Stage 2: Author & Validate Repository Profiles

All 90 repositories from OriGent already have validated templates under `harness/repos/<language>/<repo_slug>.py` and repo addenda under `prompts/case_config/<repo_slug>_case_config_prompt.md` (see [repositories.md](repositories.md)).

### Option A: Use an Existing Template Directly

Render and build any existing base profile (`ImageBase`), tagging it with the profile's `image_name` (from `meta.json`):

```bash
python3 scripts/render_repo_template.py \
  --template harness.repos.verilog.microwatt:template \
  --profile ghdl5-vunit-powerpc64 \
  --output-dir build/microwatt-base \
  --metadata-json build/microwatt-base/meta.json

docker build --network host -t hwe-microwatt-ghdl5-vunit-powerpc64:v1 build/microwatt-base
```

To render a prepared commit image (`ImageDefault`) on top of that base image:

```bash
python3 scripts/render_repo_template.py \
  --template harness.repos.verilog.microwatt:template \
  --profile ghdl5-vunit-powerpc64 \
  --base-commit <40-hex-base-sha> \
  --prepare-script path/to/prepare_script.sh \
  --image-name hwe-microwatt-pr101:v1 \
  --output-dir build/microwatt-pr101 \
  --metadata-json build/microwatt-pr101/meta.json

docker build --network host -t hwe-microwatt-pr101:v1 build/microwatt-pr101
```

### Option B: Onboard a New Repository with Automated Profile Agents

`run_hwe_repo_profiles_codex.py` launches an isolated Codex worker using `prompts/profile_generation/generate_repo_profile.md` and `skills/repo-template/SKILL.md`:

```bash
python3 scripts/run_hwe_repo_profiles_codex.py \
  --input inputs/selections/candidates.jsonl \
  --manifest inputs/selections/selected_repositories.csv \
  --output-dir profile_runs/profile_gen \
  --codex-home "$CODEX_HOME" \
  --repo owner/new-hw-repo \
  --workers 1
```

Following `skills/repo-template/references/repo-template-workflow.md`, the agent:
1. Audits historical base commits, build systems, and toolchain epochs.
2. Implements `harness/repos/<language>/<repo_slug>.py` reusing `harness/repos/common.py`.
3. Builds each base profile locally and runs **Stage A** direct probes on 2–4 representative commits.
4. Writes `prompts/case_config/<repo_slug>_case_config_prompt.md`.
5. Runs a **Stage B** readiness batch (20 stratified candidates) and admits the repository only when at least 3 candidates (and at least 1 per profile) pass independent four-container reverification with zero template/infrastructure bugs.

---

## Stage 3: Per-PR Case Construction & Four-Stage Execution

For each candidate PR in an admitted repository, `s09_run_hwe_case_config_codex.py` runs an agent guided by `prompts/case_config/common_case_config_prompt.md`, the repository addendum, and `skills/repo-template/references/case-validation-contract.md`:

```bash
python3 scripts/s09_run_hwe_case_config_codex.py \
  --input inputs/selections/candidates.jsonl \
  --repo chipsalliance/chisel \
  --output-dir profile_runs/repositories/chipsalliance__chisel/generation \
  --case-artifact-root profile_runs/repositories/chipsalliance__chisel/case_artifacts \
  --build-context-root profile_runs/repositories/chipsalliance__chisel/build_contexts \
  --codex-home "$CODEX_HOME" \
  --workers 8 \
  --max-workers-per-repo 8
```

Inside each case, the agent writes `prepare_script.sh`, self-contained `test.sh`, and self-contained `regression.sh`, then invokes the deterministic local executor (`scripts/run_hwe_case_local.py`), which builds the prepared image and executes the **four-stage validation matrix** in four fresh containers (`8 CPU / 64Gi / 2048 PIDs`):

| Stage | Container State | Script | Required Outcome |
| --- | --- | --- | --- |
| `base_test` | Prepared `base_sha` only | `test.sh` | `fail` (with expected target failure signature) |
| `base_regression` | Prepared `base_sha` only | `regression.sh` | `pass` |
| `gold_test` | Prepared `base_sha` + `gold.patch` | `test.sh` | `pass` (with expected target pass signature) |
| `gold_regression` | Prepared `base_sha` + `gold.patch` | `regression.sh` | `pass` |

You can also run `scripts/run_hwe_case_local.py` directly when debugging a single case:

```bash
python3 scripts/run_hwe_case_local.py \
  --artifact-dir path/to/case_artifact \
  --template harness.repos.scala.chisel:template \
  --profile <profile-name> \
  --base-commit <40-hex-sha> \
  --image-name hwe-debug-chisel-p1033:v1 \
  --build-context-dir path/to/build_context \
  --base-test-signature '<expected failure marker>' \
  --gold-test-signature '<expected pass marker>' \
  --output-json path/to/case_artifact/logs/local_execution.json
```

---

## Stage 4: Mechanical Acceptance & Independent Reverification

First apply mechanical contract checks (required fields, non-empty scripts/signatures, no forbidden `git apply`/`git diff`/`gold.patch` shortcuts inside tests):

```bash
python3 scripts/filter_hwe_case_acceptance.py \
  --input profile_runs/repositories/chipsalliance__chisel/generation \
  --output-dir profile_runs/repositories/chipsalliance__chisel/mechanical
```

Then independently rebuild each prepared image from `prepare_script` and re-execute all four stages in fresh containers:

```bash
python3 scripts/reverify_hwe_case_local.py \
  --input profile_runs/repositories/chipsalliance__chisel/mechanical/mechanical_kept.jsonl \
  --output-dir profile_runs/repositories/chipsalliance__chisel/reverify
```

For concurrent batch reverification across a completed generation directory (containing `summary.json` and `results.jsonl`), `scripts/run_hwe_case_review_pipeline.py` writes directly to `<output-dir>/reverify/reverify_kept.jsonl`.

---

## Stage 5: Problem-Statement Generation & Independent Review (PSGen)

Collect all accepted/reverified cases for a repository and verify their prepared `HEAD` commits inside the built Docker images:

```bash
python3 scripts/collect_hwe_psgen_inputs.py \
  --repo chipsalliance/chisel \
  --source profile_runs/repositories/chipsalliance__chisel/reverify/reverify_kept.jsonl \
  --output-dir profile_runs/psgen-chipsalliance__chisel
```

Generate problem statements (`prompts/psgen/hwe_psgen_gen.md`) and run independent leakage/clarity review (`prompts/psgen/hwe_psgen_verify.md`, up to `--max-rounds 3` revisions):

```bash
python3 scripts/run_hwe_psgen_codex.py all \
  --input profile_runs/psgen-chipsalliance__chisel/input.jsonl \
  --output-dir profile_runs/psgen-chipsalliance__chisel/out \
  --codex-home "$CODEX_HOME" \
  --model "<your-model-id>" \
  --workers 8
```

`run_hwe_psgen_codex.py` enforces mechanical anti-leak checks (forbidding artifact paths, script names, or gold-patch spoilers) and accepts only cases whose reviewer returns `approved` or `revised`.

---

## Stage 6: Export Standard Harbor Tasks

Materialize accepted cases + approved problem statements into standard Harbor task directories (`instruction.md`, `task.toml`, `tests/{test.sh,target.sh,regression.sh,baseline_head.txt}`):

```bash
python3 scripts/export_harbor_tasks.py \
  --repo chipsalliance/chisel \
  --case-source profile_runs/repositories/chipsalliance__chisel/reverify/reverify_kept.jsonl \
  --psgen profile_runs/psgen-chipsalliance__chisel/out/verified.jsonl \
  --workspace ./harbor_workspace \
  --job-name chisel-export
```

Pass `--flat` to write tasks directly under `<workspace>/tasks/<instance_id>/` (matching `HARBOR_TASKS_DIR` in `miles_agent_server.py`), and pass `--template path/to/harbor_job_template.json` (plus `--api-base-url`, `--provider-name`, `--model-id`) if you also want to emit a Harbor batch job JSON.

---

## Troubleshooting

- **Shared Docker safety**: Never run broad `docker system prune` or `docker rm -f $(docker ps -aq)` while concurrent workers are building or verifying cases. `run_hwe_case_local.py` tracks and removes only its own containers.
- **Rootless Docker & `--network host`**: Templates assume `docker build --network host` during image preparation so host proxies and local registries work consistently; runtime task containers exported by `export_harbor_tasks.py` default to `network_mode = "no-network"` during agent solving.
- **Worktree cleanup**: Case workers explore the shared repository clone via detached worktrees under `/tmp/hwe-case-worktrees`; `s09_run_hwe_case_config_codex.py` cleans up exact per-case paths automatically on exit or timeout.
