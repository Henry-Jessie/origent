# HWE Case Validation Contract

## Contents

- Inputs
- Required Artifacts and Ownership
- Script Rules
- Four Required Stages
- Result Schema
- Result and Status Enums
- Acceptance

## Inputs

The case-configuration agent receives:

```text
repository identity
base_sha
PR title and body
linked issue context
gold.patch
repository template and profile metadata
repository-specific case prompt
```

The agent may inspect `gold.patch` to understand the bug, affected module, trigger,
and expected behavior. Final tasks and downstream solving agents must not receive
`gold.patch`, `prepare_script`, `test.sh`, or `regression.sh`.

## Required Artifacts and Ownership

Each case produces one complete preparation script and exactly two persisted test
scripts:

```text
prepare_script
test.sh
regression.sh
```

Persist `prepare_script` in `result.json`. The outer runner may materialize it as a
task-local `prepare.sh` only to pass it to
`scripts/render_repo_template.py --prepare-script`.

Ownership is fixed:

- The local executor checks out `base_sha`, materializes `prepare_script`, builds the
  prepared image, applies `gold.patch`, and creates fresh validation containers.
- `prepare_script` performs all commit-specific dependency installation,
  configuration, and generated-code setup after checkout. It must be complete and
  must not read or apply `gold.patch`, switch or reset commits, or decide whether the
  case passes.
- `test.sh` verifies the target behavior repaired by `gold.patch`. The intended
  signal must fail on the base state and pass on the gold state.
- `regression.sh` verifies meaningful related behavior that should remain valid. It
  must pass on both base and gold states and must not be a no-op or a duplicate of
  `test.sh`.

Preparation has its own image-build timeout set by the outer runner. It does not
consume the 1,200-second execution allowance of either test script.

### Shared Docker Host Safety

The Docker daemon is shared by concurrent cases. Outside the supplied local
executor, do not perform state-changing Docker operations. Read-only inspection
such as `docker ps`, `docker image inspect`, and reading case-owned logs is allowed.

Never stop, kill, remove, prune, retag, or restart containers, images, builders,
caches, Docker or BuildKit services, or host processes not owned by the current
case. Do not run broad `docker stop`, `docker kill`, `docker rm`, any Docker prune
command, `pkill`, `killall`, or service restarts. The supplied executor may create
and clean resources owned by the current case. If progress would require changing
shared Docker resources, record the case failure and stop.

## Script Rules

`prepare_script`, `test.sh`, and `regression.sh` must use:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

`test.sh` and `regression.sh` must:

- create any temporary testbench, stimulus, input, or configuration internally;
- run a real compile, simulation, formal, or software-driven verification flow;
- use exit status as the primary result signal;
- avoid persisted auxiliary test files;
- avoid `git apply`, `patch`, `git reset`, `git checkout`, and patch path arguments;
- avoid reading `gold.patch`, task metadata, `git diff`, `git status`, or static
  source text to decide PASS or FAIL;
- verify observable behavior rather than a particular golden implementation;
- do not require exact warning or error text, exception class names, diagnostic
  formatting, generated symbol names, or other gold-specific details unless the
  PR, related issue, public API, or specification makes that exact detail part of
  the behavior. Otherwise check the warning or exception category, trigger, and
  semantic content while still rejecting unrelated failures.

They may parse outputs produced by the dynamic verification run, including simulator
stdout, generated logs, reports, traces, and waveforms. This does not permit reading
repository source files or diffs as a substitute for execution.

### Scope and Proportionality

- Keep validation proportional: `test.sh` should target one repaired behavior,
  and `regression.sh` should cover a small set of directly related invariants.
- Once this pair can demonstrate the required four-stage matrix, do not expand
  it with broad unrelated suites, repeated equivalent builds, or retries and
  fallbacks unsupported by observed failures.

When practical, emit parseable markers:

```text
HWE_BENCH_RESULTS_START
TEST: <name> ... PASS|FAIL
HWE_BENCH_RESULTS_END
```

One execution of either test script must finish within 1,200 seconds.

## Four Required Stages

Run every stage in a fresh local Docker container from the prepared image:

| Stage | Patch state | Script | Expected result |
|---|---|---|---|
| `base_test` | base only | `test.sh` | fail with intended signal |
| `base_regression` | base only | `regression.sh` | pass |
| `gold_test` | base plus `gold.patch` | `test.sh` | pass |
| `gold_regression` | base plus `gold.patch` | `regression.sh` | pass |

The prepared image already contains the result of `prepare_script`. The local executor
owns baseline restoration and patch application. Bind the same `test.sh` and
`regression.sh` bytes into every relevant container. Each container must use host
networking, `8 CPU`, `64Gi` memory, and the template workdir.

## Result Schema

Write `result.json` with all fields present:

```json
{
  "status": "success",
  "repo": "owner/repo",
  "case_id": "owner__repo-pr-123",
  "number": 123,
  "base_sha": "40-hex commit",
  "profile": "profile-name",
  "prepared_image": "image:tag",
  "prepared_runtime": "local_docker",
  "workdir": "/workspace/repo",
  "prepare_script": "#!/usr/bin/env bash\n...",
  "test_script": "#!/usr/bin/env bash\n...",
  "regression_script": "#!/usr/bin/env bash\n...",
  "prepare_result": "pass",
  "base_test_result": "fail",
  "base_test_signature": "target failure signature",
  "base_regression_result": "pass",
  "gold_test_result": "pass",
  "gold_test_signature": "target pass signature",
  "gold_regression_result": "pass",
  "failure": null,
  "logs": {
    "prepare": "path",
    "base_test": "path",
    "base_regression": "path",
    "gold_test": "path",
    "gold_regression": "path"
  },
  "notes": []
}
```

## Result and Status Enums

Allowed values for `prepare_result` are:

```text
pass
error
timeout
not_run
```

Allowed values for each of the four stage result fields are:

```text
pass
fail
error
timeout
not_run
```

Use `fail` only when the intended behavioral assertion or target signature is
observed. An unrelated compilation failure, missing dependency, infrastructure
failure, or malformed test is `error`, not a successful fail-to-pass signal. Use
`not_run` for stages skipped after an earlier failure.

Allowed status values and meanings are:

```text
success:
  Preparation passes and the worker observes the required four-stage matrix.

task_quality_issue:
  The sourced PR cannot support the required task: the patch does not apply, the
  base already has the target behavior, the gold patch does not fix it, the signal
  is unrelated, or a meaningful related regression cannot be constructed.

uncreatable:
  External infrastructure prevents reliable validation, such as image-pull failures,
  reproducible resource exhaustion, or unavailable required services.

repo_template_needs_update:
  A valid task needs a durable repository-level capability missing from the
  template, such as a system dependency, historical toolchain, checkout support,
  or corrected profile boundary.
```

On failure, keep the four result fields and set `failure` to:

```json
{
  "stage": "profile_selection|prepared_image_render|prepared_image_build|container_execution|prepare_script|base_test|base_regression|gold_patch_apply|gold_test|gold_regression|timeout|flaky|task_not_reproducible",
  "reason": "concise evidence-backed explanation"
}
```

## Acceptance

Mechanical acceptance requires:

```text
status == success
prepare_result == pass
base_test_result == fail
base_regression_result == pass
gold_test_result == pass
gold_regression_result == pass
```

Mechanical acceptance also checks that all required fields are present, the three
scripts are non-empty, the two test scripts contain no forbidden patch or repository
reset operations, and the target signatures are non-empty.

Independent reverify must rebuild the prepared image from the recorded
`prepare_script` and repeat all four stages in fresh local Docker containers. A
successful generation result without successful independent reverify does not enter
the accepted dataset or authorize full-repository Case generation.
