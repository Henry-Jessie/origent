# Surelog Case Configuration Guidance

Use the repository template at `harness.repos.cpp.surelog:template` and the explicit
profile `gcc11-cmake-history`.

## Repository and Profile

- Repository: `chipsalliance/Surelog`
- Workdir: `/workspace/surelog`
- Base image: `hwe-surelog-gcc11-cmake-history:v2`
- Profile: `gcc11-cmake-history`
- Prepared runtime: local Docker with host networking, 8 CPUs, and 64 GiB memory

The selected history contains both C++11 and C++17 Surelog revisions, CMake 2.8
through 3.20 metadata, and several vendored dependency layouts. GCC 11 and CMake
3.22 cover the verified range. Exact UHDM, ANTLR, FlatBuffers, JSON, and GoogleTest
gitlinks belong to each selected base commit.

## Complete Preparation

The case-owned `prepare_script` must be complete. For the standard source build,
run:

```bash
/usr/local/bin/hwe-surelog-prepare
```

This initializes the selected commit's submodules, installs the small Python
regression dependencies, configures Release mode with GCC 11 and ccache, builds the
correct historical Surelog executable target, and exposes the executable uniformly
as `build/bin/surelog`.

Add commit-specific generated-code or dependency steps only when the selected base
demonstrates that they are required. Do not apply the gold patch during preparation.

## Rebuild Inside Every Stage

Preparation contains a base-state binary. A gold-stage container applies the patch
after that image was built. Therefore every `test.sh` and `regression.sh` that runs
Surelog must first execute:

```bash
/usr/local/bin/hwe-surelog-rebuild
```

This performs an incremental build of the correct historical target and preserves
the uniform `build/bin/surelog` path. Omitting this step causes gold stages to test
the unpatched executable.

## Focused Dynamic Verification Routes

Prefer a small temporary SystemVerilog input created inside each test script. Useful
observable routes include:

- parser or grammar acceptance through `build/bin/surelog -parse`;
- preprocessor behavior through `-writepp` and the generated `slpp_*` output;
- elaboration and parameter behavior through `-d uhdm -elabuhdm` output;
- focused repository regression filters when their expected result exercises the
  repaired behavior rather than merely matching a patch-added golden file;
- Surelog's fatal, syntax, error, warning, and note summaries and its process return
  bitmask.

Use an intended parser diagnostic as a base failure only when it directly expresses
the repaired behavior. Missing dependencies, unrelated compilation errors, malformed
stimulus, or a generic nonzero return are errors.

Do not use source inspection, static greps of implementation files, `git diff`, or
the patch contents as the pass/fail signal. Parsing generated logs, preprocessed
files, UHDM dumps, and other outputs from the dynamic Surelog invocation is allowed.

## Test and Regression Scripts

Both scripts must be self-contained and begin with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

Create temporary inputs with `mktemp -d`, clean them with a trap, rebuild Surelog,
run one focused command, and emit a precise marker. The target script covers one
repaired behavior. The regression script covers a small directly related invariant,
such as a neighboring legal grammar form, an active preprocessor branch, or a simple
parameter form that must remain valid.

Do not run the complete Surelog regression suite when a focused target and one
related invariant establish the required matrix.

Some historical gold patches also update a submodule gitlink alongside Surelog
source. Before each incremental build, `hwe-surelog-rebuild` compares the current
gitlink with the prepared revision and materializes the exact changed revision as
a source archive without retaining nested Git history. Both target and regression
scripts must use this helper, so gold stages compile against the patched UHDM or
other dependency revision.

The base helper also applies the GCC 11 GoogleTest warning compatibility to both
historical ANTLR layouts, `third_party/antlr4/runtime` and
`third_party/antlr4_fast/runtime`. Do not add Case-local compiler flag workarounds
for the repeated `maybe-uninitialized` failure.

## Required Matrix and Statuses

The required result is:

| Stage | Expected result |
|---|---|
| `base_test` | fail with the intended target signature |
| `base_regression` | pass |
| `gold_test` | pass with the intended target signature |
| `gold_regression` | pass |

Follow `skills/repo-template/references/case-validation-contract.md`
for artifact ownership, forbidden operations, result fields, status definitions,
and mechanical acceptance. Persist a complete `prepare_script`, `test.sh`,
`regression.sh`, and contract-shaped `result.json`.
