# gem5 Case-Configuration Addendum

The authoritative artifact ownership, script restrictions, status definitions,
and acceptance rules are in
`skills/repo-template/references/case-validation-contract.md`.
Follow that contract without weakening it.

## Repository Profile

Use the explicit profile `gcc11-scons`.

- Repository-level image: `hwe-gem5-gcc11-scons:v1`
- Workdir: `/workspace/gem5`
- Base OS: Ubuntu 22.04
- Host toolchain: GCC/G++ 11, Python 3.10, and SCons 4.x
- Guest toolchains: `riscv64-linux-gnu-gcc` and
  `aarch64-linux-gnu-gcc`

This single profile covers the selected July 2023 through May 2026 history.
The oldest candidates use C++17 and accept GCC 7 or newer. The repository
raised the minimum to GCC 10 in May 2024, moved to C++20 in June 2025, and
subsequently requires GCC 11 or newer. GCC 11 satisfies all of those epochs.
The selected history has no git submodules.

## Build and Verification Routes

gem5 uses the top-level `SConstruct`. Put all commit-specific configuration,
dependency installation, generated-code setup, and initial target builds in
the case-owned `prepare_script`. Keep `test.sh` and `regression.sh`
self-contained and focused.

Prefer the smallest target that exercises the changed behavior:

- A C++ GoogleTest source such as `src/base/foo.test.cc` generally maps to
  `scons -j8 build/ALL/base/foo.test.opt`, followed by that executable and a
  narrow `--gtest_filter=Suite.Test` selection.
- Prefer adding an ephemeral GoogleTest stimulus to an existing `.test.cc`
  translation unit and rebuilding it with SCons over manually linking gem5
  sources. If a standalone compile is genuinely smaller, generated headers
  require `-Isrc -Iext -Ibuild/<CONFIG>` (for example `-Ibuild/ALL`) after
  SCons configuration, and the command must link every required gem5 object.
- ISA decoder or execution changes usually require an architecture build such
  as `build/RISCV/gem5.opt`, `build/ARM/gem5.opt`, or a precise architecture
  unit-test target. The profile includes RISC-V and AArch64 cross-compilers so
  a script can create a temporary guest program when that is the smallest
  observable route.
- Python/stdlib behavior normally requires a prepared `build/ALL/gem5.opt` or
  architecture-specific `gem5.opt`; run Python configuration scripts through
  that binary rather than treating Python source inspection as execution.
- A single system-test suite may be run with `tests/main.py run --skip-build
  --uid <SuiteUID>` after its exact gem5 binary is prepared. Avoid the broad
  quick, long, or very-long suites.

Both persisted scripts should invoke the relevant incremental SCons target
before execution. This is important because the prepared image contains the
base build, while the local executor applies `gold.patch` only inside each
fresh gold container. Incremental SCons must rebuild affected generated or C++
outputs there. Do not use a source-text or diff check as the behavioral signal.

gem5 binaries do not implement a `--version` option. Do not run
`gem5.opt --version` as a preparation smoke check: it exits nonzero after a
successful build. Use `test -x <build-path>/gem5.opt`, `gem5.opt --help`, or,
preferably, a small real configuration appropriate to the case.

## Historical and Dependency Traps

- Use the build path that exists at the selected commit. `build/ALL` is common,
  but an ISA-specific target is often much smaller for architectural cases.
- SCons generates decoder, SimObject, protobuf, and configuration sources.
  Preparation must build every target needed by both scripts; do not move
  generated-code setup into a one-off auxiliary file.
- Test discovery can import many Python files and may emit irrelevant discovery
  warnings. Select one exact GoogleTest or one exact system-test UID and assert
  its observable output and exit status.
- Many system tests download large gem5 resources. Prefer a temporary local
  guest program or focused unit target when it demonstrates the same behavior.
  If an external resource is essential, preparation must fetch and cache it
  completely and failures must be classified by the case contract.
- KVM, GPU, full-system, and distributed simulations may require unavailable
  host capabilities or very large resources. Do not silently replace their
  intended signal with compilation-only success.
- Build output is commit-specific. Do not reuse a target from another checkout,
  reset or switch commits in case scripts, or use retries to hide deterministic
  failures.

## Required Matrix and Runtime

The local executor owns checkout, patch application, baseline restoration, and
fresh containers. It must render a case-owned prepared image from the complete
`prepare_script`. Every stage uses host networking, the template workdir, 8
CPUs, and 64 GiB:

| Stage | Script | Required result |
|---|---|---|
| `base_test` | `test.sh` | intended behavioral fail |
| `base_regression` | `regression.sh` | pass |
| `gold_test` | `test.sh` | pass |
| `gold_regression` | `regression.sh` | pass |

Use the exact same `test.sh` bytes for base and gold and likewise for
`regression.sh`. A target compile error, missing simulator dependency, resource
failure, or absent test is an error, not the intended base failure. Emit exact,
non-empty target fail/pass signatures and classify every outcome using the
status definitions in the case-validation contract.
