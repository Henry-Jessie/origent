# modm Repository Case Guidance

This addendum applies only to `modm-io/modm`. The common Case prompt and
`skills/repo-template/references/case-validation-contract.md` remain
authoritative, including all status definitions, artifact ownership, script
rules, and acceptance requirements.

## Repository profiles

The template import is `harness.repos.cpp.modm:template`; every profile uses
`/workspace/modm` and a repository-level image built from a full-history clone.

- `legacy-gcc9` / `hwe-modm-legacy-gcc9:v1` uses Ubuntu 20.04 with GCC 9 and
  10. Select it when the base's generated SCons resources detect GCC 7-10, or
  for the 2018-era C++14/17 layouts before compiler detection was added.
- `modern-gcc12` / `hwe-modm-modern-gcc12:v1` uses Ubuntu 22.04 with GCC
  10-12. Select it when the base detects GCC 10-13 and does not require GCC
  14/15. This covers the main C++20 and early C++23 epoch.
- `recent-gcc14` / `hwe-modm-recent-gcc14:v1` uses Ubuntu 24.04 with GCC
  11-14. Select it when
  `tools/build_script_generator/scons/resources/SConscript.in` detects GCC 14
  or 15, or for a recent C++23 base whose generated build uses the unversioned
  system compiler.

Do not choose solely from the PR creation date: a few candidate base commits
have compiler metadata from a different date epoch. Inspect the file at
`base_sha` with `git show`. All profiles also provide current lbuild/SCons,
native Clang, ARM GNU, AVR GNU, OpenOCD, and QEMU user-visible tooling; select
only one existing profile per case.

The legacy profile intentionally provides two pinned Python tool environments.
Inspect `repo.lb` at the selected base before generating:

- use `/opt/modm-2018-venv/bin` (lbuild 1.4.0 and SCons 3.1.2) when
  `min_lbuild_version` is absent or declares the 1.4 era; these old repository
  files include configuration names that newer lbuild releases reject;
- use `/opt/modm-venv/bin` (lbuild 1.14.1 and SCons 3.1.2) for later
  `legacy-gcc9` bases;
- use `/opt/modm-venv/bin` (lbuild 1.21.8 and SCons 4.8.1) for the modern and
  recent profiles.

Set `PATH` to the chosen environment for every lbuild, SCons, and Make command
in preparation. Do not install an alternative version from the network unless
observed base-commit metadata proves that none of these pinned pairs applies.

## Build and dependency model

`repo.lb` is the lbuild repository definition. lbuild generates a project and
SCons performs native or cross compilation. The historical hosted unit-test
entry point is one of:

```bash
make -C test test-hosted-linux   # earliest 2018 layout
make -C test run-hosted-linux    # later layout
```

Later layouts generate under `build/generated-unittest/hosted`; the earliest
layout uses `build/unittest/hosted`. Useful embedded compile-only targets are
listed in `test/Makefile`, and `test/all/run_all.py` drives broader device HAL
compilation. Prefer a focused unit target, generated minimal project, or small
software harness over a broad compile-all run.

The source tree uses Git submodules under `ext/`. They are not initialized in
the repository-level image because the required paths and gitlinks vary by
commit. A complete case-owned `prepare_script` must initialize the exact
submodules needed by its selected build route after checkout. For the
repository's hosted unit-test route, this is the robust pattern:

```bash
git submodule sync --recursive
git submodule update --init --recursive --jobs 8
```

The profile images rewrite the repository's historical public
`git@github.com:` and `ssh://git@github.com/` submodule URLs to GitHub HTTPS;
do not add credentials or case-local URL rewrites for those entries.

Narrower path-limited initialization is preferred when inspection proves the
case needs fewer dependencies. Do not initialize submodules in the normalized
host clone. Dependency initialization, lbuild generation, and any reusable
compilation belong in `prepare_script`, never in `test.sh` or `regression.sh`.
The prepared image preserves the superproject and initialized submodule Git
metadata so a gold patch that advances a gitlink can check out the matching
dependency commit in each fresh gold-stage container.

## Case-owned preparation

The `prepare_script` must start with the contract prologue and completely
prepare the checked-out base. Verify the selected profile's compiler matches
the generated SCons detection list. Typical preparation is:

1. initialize the required submodules;
2. use the profile's installed lbuild/SCons rather than installing an
   unbounded latest tool at test time;
3. generate the relevant hosted or target project;
4. build reusable libraries or unit-test binaries needed by both scripts;
5. leave the prepared tree deterministic and runnable without another network
   fetch.

Do not apply or inspect `gold.patch` from preparation, change commits, encode a
PASS/FAIL decision, or place patch application in any persisted script. The
local executor snapshots the prepared superproject and its initialized
submodule worktrees into the case image while retaining their Git metadata.

## Focused dynamic verification

Many PRs change `.hpp.in`, `.cpp.in`, linker templates, or `module.lb` files.
For generated files, exercise lbuild generation and then compile or run the
generated output; do not decide by reading template source. Good focused
patterns include:

- run one existing hosted unit-test group through its generated SCons project;
- have the script create a temporary C++ harness with `mktemp -d`, compile it
  against prepared/generated headers and sources, then execute assertions;
- for register-oriented HAL code, compile and run against the repository's
  mock platform or a purpose-built temporary mock that records observable
  register operations;
- for linker/startup changes, generate a small target project and dynamically
  inspect the linked ELF with `readelf`, `objdump`, or `nm` for the resulting
  sections/symbol values;
- for compile-time API behavior, compile and execute a small program whose
  runtime assertions expose the repaired semantics. A compiler diagnostic
  alone is suitable only when the public contract is specifically compile
  acceptance/rejection.

Each `test.sh` and `regression.sh` must create any auxiliary harness, mock,
configuration, or stimulus itself in a temporary directory and clean it with a
trap. Both scripts must use the same bytes for base and gold. The test must
observe the repaired behavior and emit stable semantic markers; the regression
must exercise a distinct, directly related invariant and cannot be a no-op or
a duplicate.

Physical boards, USB programmers, serial devices, CAN interfaces, and live
peripherals are unavailable. Do not claim a hardware-only signal. Prefer
hosted execution, mocks, generated code, ELF inspection, or compile-only target
validation with a meaningful observable assertion. Classify a genuinely
hardware-only task according to the contract rather than weakening the test.

## Required result matrix and runtime

The case-owned prepared image must be rendered from the selected repository
profile using the complete `prepare_script`. The executor must verify metadata,
image identity, `/workspace/modm`, host networking, and `8 CPU / 64Gi`. It must
then run the exact scripts in four fresh containers:

| Stage | Expected |
|---|---|
| base `test.sh` | intended target failure |
| base `regression.sh` | pass |
| gold `test.sh` | pass |
| gold `regression.sh` | pass |

Use the status definitions and complete `result.json` schema from
`skills/repo-template/references/case-validation-contract.md`
without alteration. A compilation/dependency/infrastructure error is not the
intended base failure, and generation success is not acceptance without the
independent local-Docker reverify performed by the outer workflow.
