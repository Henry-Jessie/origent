# HWE-Bench SFT Repository Profile Task

Use `$repo-template` to design and readiness-validate one repository profile.

## Task Inputs

```text
repo: {{REPO}}
repo_slug: {{REPO_SLUG}}
language_dir: {{LANGUAGE_DIR}}
clone_path: {{CLONE_PATH}}
candidate_jsonl: {{CANDIDATE_JSONL}}
template_output_path: {{TEMPLATE_OUTPUT_PATH}}
case_prompt_output_path: {{CASE_PROMPT_OUTPUT_PATH}}
profile_run_root: {{PROFILE_RUN_ROOT}}
codex_home: {{CODEX_HOME}}
```

Before implementing, inspect the target candidate metadata and repository build
files, then select the smallest useful subset from the admitted HWE reference pool
documented in the Skill's project context. Read only the selected references and
report their paths and selection rationale.

Use the supplied `codex_home` for this outer worker and every Stage B Case worker.
Every `scripts/s09_run_hwe_case_config_codex.py` invocation must pass
`--codex-home {{CODEX_HOME}}`. Do not use another Home, copy authentication state,
log out, or start an interactive login flow.

Work only on `{{REPO}}`. Read the skill and all references it requires before taking
actions.

Complete the Skill's required workflow with these task-local values. Do not launch
full-repository Case generation.

Stage B is the bounded 20-candidate repository-readiness batch defined by the Skill.
Do not use the legacy 3-6-case smoke. Use all candidates only when the repository
has fewer than 20.

Keep profile artifacts under the supplied `profile_run_root`: use
`contexts/<profile_name>/` for rendered contexts, `stage_a/` for Stage A evidence,
and `stage_b/` for Stage B input, generation and validation. Stage B Case workers
must explicitly use `--output-dir {{PROFILE_RUN_ROOT}}/stage_b/generation`,
`--case-artifact-root {{PROFILE_RUN_ROOT}}/stage_b/case_artifacts`, and
`--build-context-root {{PROFILE_RUN_ROOT}}/stage_b/build_contexts`.
Record the final admission decision and its actual evidence paths in
`{{PROFILE_RUN_ROOT}}/admission.json`. Keep template code and the Case prompt at
their supplied output paths.

Before finishing, report the selected references and rationale, template path, case
prompt path, profile definitions, rendered contexts, local image build and container
checks, Stage A evidence, Stage B results or blocker, and limitations.
