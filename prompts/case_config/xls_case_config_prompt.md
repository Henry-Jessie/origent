# Google XLS Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract defines artifact ownership, script restrictions, the four-container
matrix, result fields, status meanings, and acceptance.

## Repository Profile

Repository: `google/xls`

Template: `harness.repos.cpp.xls:template`

Workdir: `/workspace/xls`

Use the single `bazelisk-history` profile for every selected commit:

- image: `hwe-xls-bazelisk-history:v2`
- base system: Ubuntu 22.04 with GCC/G++ 11, Python 3.10, JDK 11, CMake, Ninja,
  Bison, Flex, SWIG, BLAS, LAPACK, and the terminal/XML development libraries
  used by the repository's historical Linux images
- Bazel launcher: Bazelisk 1.29.0, with Bazel 3.2.0, 4.0.0, 5.2.0, 6.4.0,
  6.5.0, 7.4.1, and 7.7.1 already downloaded
- prepared-image construction and validation run as the unprivileged `hwe`
  user so historical rules_python hermetic runtimes do not reject UID 0

The selected set has 681 rows and 648 unique base commits from 2020 through
2026. The launcher honors `.bazelversion` when present. For older commits without
that file, it reads the Bazel version documented by the checked-out README;
the 2024 interval that intentionally supported both Bazel 6 and 7 but documented
no exact version uses 7.4.1. Do not override this selection by PR date.

## Complete Case Preparation

A case-owned `prepare_script` replaces the template default. It must install any
commit-specific Python packages and build every executable or test target used by
the two persisted scripts. For Bazel-backed cases, prefer exact labels and bounded
parallelism:

```bash
bazel --batch build -c opt --jobs=8 //xls/path:focused_target
test -x bazel-bin/xls/path/focused_target
```

Use `--batch` for preparation and validation. Each validation stage starts in a
fresh container, and a resident Bazel server from preparation is neither needed
nor available. Keep the target set narrow because even a small XLS binary can pull
LLVM, Protobuf, Abseil, Z3, or the hermetic compiler toolchain into the first build.

The earliest selected DSLX implementation is Python. A Python-only parser or type
system case may install its demonstrated runtime packages in `prepare_script` and
execute the checked-out modules directly. For example, the 2020 parser works with
`absl-py==1.4.0` under the image's Python 3.10. Do not invoke Bazel merely to wrap a
pure-Python behavioral check.

## Rebuild After Patch Application

Prepared Bazel images contain outputs built from the base source. The executor
applies `gold.patch` later in a fresh container. Both `test.sh` and
`regression.sh` must therefore repeat the same focused `bazel --batch build` or
`bazel --batch test` command before running the target. This is normally an
incremental no-op on the base image and recompiles affected files on the gold
image. A script that only runs the binary saved during preparation cannot prove a
C++ source fix.

Python-only scripts import or execute the checked-out source afresh in each stage,
so a separate rebuild is unnecessary for those cases.

## Dynamic Verification Guidance

Create every DSLX program, XLS IR package, input, expected result, and small driver
inside `test.sh` or `regression.sh`, normally under `/tmp`. Do not rely on a test
file or Bazel target introduced only by the gold patch; identical script bytes must
run against both states.

Useful focused entry points include:

- the historical Python DSLX parser for early parser and binding behavior;
- `//xls/dslx:interpreter_main` for parsing, typechecking, and running DSLX tests;
- `//xls/dslx/ir_convert:ir_converter_main` for DSLX-to-IR conversion on modern
  layouts, while early layouts place `ir_converter_main` directly under
  `//xls/dslx`;
- `//xls/tools:opt_main` and `//xls/tools:eval_ir_main` for self-contained IR
  parsing, optimization, and execution;
- a narrow existing C++ or Python test target with a test filter when the target
  and selected test already exist at the base commit.

For fixes that replace a crash or internal assertion with a user-facing error, the
target script may capture the tool's nonzero exit and return success only after it
observes the corrected diagnostic. An unrelated compile failure, dependency error,
timeout, or different parser error is not the intended base signal. Runtime,
optimization, scheduling, code-generation, and interpreter changes require an
executed behavior check rather than source-text inspection.

`regression.sh` must exercise a related valid parser, converter, optimizer, or
runtime path that passes in both states. It cannot repeat the target input or only
print a version.

## Historical Traps

- Some 2020--2022 WORKSPACE files pin GitHub-generated ZIP archives whose current
  bytes no longer match the recorded checksum. This is an upstream historical
  archive problem. Prefer a direct Python route for a genuinely Python-only case.
  For a C++ case, change dependency metadata only when the exact failing archive
  and current bytes have been verified during preparation; otherwise use
  `uncreatable` rather than bypassing checksum verification.
- One short Bazel 6.4 stamping transition writes
  `linkstamp = ["build_embed.cc"]` in `xls/common/BUILD`, while that rule requires
  a scalar string. When the checked-out file contains this exact form and Bazel
  reports the matching type error, the case-owned preparation may normalize it to
  `linkstamp = "build_embed.cc"`. Do not apply this rewrite to other layouts.
- Do not force one Bazel version across the repository history. Bazel 8 is outside
  the selected set and is incompatible with part of the 7.4-era history.
- WORKSPACE and Bzlmod layouts both occur among selected commits. Let the checked-out
  `.bazelrc`, WORKSPACE, MODULE file, and lockfile control dependency mode; do not
  add a blanket `--enable_bzlmod` or `--disable_bzlmod` flag.
- DSLX files and Bazel labels moved over time. Inspect the selected commit during
  case preparation and choose labels that exist there.
- Repository-wide `//xls/...` builds and tests are unnecessary for Case validation
  and can take much longer than the 1,200-second stage allowance.
- `opt_main`, including parser-focused invocations with an empty pass list, may
  canonicalize the printed IR or omit a label that does not affect the returned
  value. For scanner and parser cases, use the tool's successful exit as the
  primary signal and, if needed, check a stable package or function marker. Do not
  require the emitted IR to preserve an input `cover` label byte-for-byte.
- Do not assume `ir_stats_main` accepts an IR path as a positional argument at
  every revision. Check the selected binary's `--help` and run one real valid-input
  probe before persisting that command in either script.
- Test outcomes must come from parsing, compilation, conversion, optimization,
  simulation, or execution. Persisted scripts must not inspect source text, the
  patch, or repository diffs to decide success.

## Prepared Case Resources

Render a case-owned prepared image and use the local executor. It supplies four
fresh containers with host networking, 8 CPUs, 64 GiB memory, and
`/workspace/xls` as the workdir. Large first-time preparations may use a 7,200-second
build timeout. Apply the status definitions and acceptance rules from the case
contract without redefining them here.
