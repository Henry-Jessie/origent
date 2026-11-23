# Verible Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract is authoritative for artifact ownership, script restrictions, the
four-container matrix, result fields, status meanings, and acceptance.

## Repository Profile

Repository: `chipsalliance/verible`

Template: `harness.repos.cpp.verible:template`

Workdir: `/workspace/verible`

Use the single `bazelisk-history` profile for every selected commit:

- image: `hwe-verible-bazelisk-history:v4`
- base system: Ubuntu 20.04, GCC/G++ 10, JDK 11, Python 3.8, CMake, Ninja,
  Bison 3.5, Flex 2.6, and the ordinary archive/build utilities used by the
  repository's historical Bazel rules
- Bazel launcher: Bazelisk 1.29.0, with Bazel 4.2.3, 6.5.0, 7.4.1, and 7.6.0
  already downloaded
- prepared-image construction and validation run as the unprivileged `hwe` user

The candidate pool has 108 rows and 100 unique base commits from November 2020
through December 2025. There are 56 older WORKSPACE rows, 40 later WORKSPACE
rows, and 12 Bzlmod-era rows. The launcher honors a checked-out
`.bazelversion`; otherwise MODULE layouts use Bazel 7.4.1, WORKSPACE commits at
or after transition `60cc641d` use 6.5.0, and older WORKSPACE commits use 4.2.3.
Do not choose or override the Bazel version from the PR date.

## Complete Case Preparation

A case-owned `prepare_script` replaces the profile smoke preparation. It must
build every executable or focused test target used by the two persisted scripts.
Prefer exact, existing labels and bounded Bazel execution:

```bash
bazel --batch build --jobs=8 //verilog/path:focused_target
# Newer source layouts normally use //verible/verilog/path:focused_target.
```

Use `git ls-tree`, `git show`, or `bazel query` during exploration to establish
the selected commit's label. Do not put repository checkout, dependency setup,
generated-code setup, or package installation in `test.sh` or `regression.sh`.
Flex/Bison sources, Abseil, GoogleTest, JSON, and other ordinary dependencies are
resolved by the checked-out Bazel metadata; no separate system-wide dependency
installation has been demonstrated as necessary.

## Rebuild After Patch Application

The prepared image contains Bazel outputs built from base source. The executor
applies `gold.patch` later in a fresh container. Each persisted script must repeat
its focused `bazel --batch build`, `bazel --batch test`, or `bazel --batch run`
route so affected sources are rebuilt in the gold container. Running only a
binary left in `bazel-bin` by preparation cannot prove a C++ fix.

Keep both scripts narrow. A test target or test case added only by `gold.patch`
cannot be the sole signal because identical script bytes must execute meaningfully
on the base state.

## Dynamic Verification Guidance

Create every SystemVerilog input, LSP/JSON-RPC message stream, configuration,
expected output, and temporary file inside the persisted script, normally below a
directory from `mktemp -d`. Useful focused routes include:

- formatter behavior through the historical
  `//verilog/tools/formatter:verible-verilog-format` label or the newer
  `//verible/verilog/tools/formatter:verible-verilog-format` label;
- lint behavior through `verible-verilog-lint` with a single named rule and a
  small generated SystemVerilog input;
- parser, preprocessor, syntax-tree, project, and symbol-table behavior through a
  focused Bazel test/filter or the corresponding syntax/preprocessor executable;
- language-server behavior through a bounded generated JSON-RPC exchange or a
  focused LSP adapter/server test that already exists at the base commit;
- narrow C++ unit tests with a test filter when the relevant executable and test
  case both exist before the patch.

The linter normally returns nonzero when it reports violations. A target script
may interpret that status only after confirming the intended lint category and
trigger; unrelated parse, build, or configuration errors are not a valid target
failure. Formatter checks should compare the formatter's stdout or rewritten
temporary file, while allowing Bazel progress output on stderr. Prefer semantic
conditions over exact diagnostic wording unless the public behavior explicitly
requires exact text.

`regression.sh` must exercise a related valid formatter, linter, parser,
preprocessor, or LSP path that passes in both states. It cannot merely print a
version, repeat the target stimulus, or run a broad unrelated repository suite.

## Historical Traps

- Source and Bazel label roots changed. Older and middle commits generally use
  `common/...` and `verilog/...`; recent Bzlmod layouts generally use
  `verible/common/...` and `verible/verilog/...`. Inspect the selected tree.
- BUILD target spelling also changed over time, including underscore versus
  hyphen forms in some tool and shell-test labels. Do not guess a modern label
  for an old commit.
- WORKSPACE and MODULE layouts both occur. Let the checked-out repository select
  dependency mode; do not add a blanket Bzlmod enable/disable flag.
- The prepared source is intentionally recorded as a small synthetic Git
  baseline. Repository stamping can emit a harmless `git describe` warning; the
  image supplies stable fallback date/version/timestamp values. Tests must not
  depend on upstream tag history.
- The image includes `grep` but does not guarantee `rg`. Persisted scripts should
  use portable shell tools available in Ubuntu 20.04.
- Repository-wide Bazel builds and tests are unnecessary and may exceed the
  1,200-second per-script allowance. Build and execute only the behavior under
  test plus a meaningful related regression.
- Test outcomes must come from parsing, formatting, linting, compilation, or
  language-server execution. Persisted scripts must not inspect source text,
  patches, or Git diffs/status to decide pass or fail.

## Prepared Case Resources

Render a case-owned prepared image and use the supplied local executor. It runs
the four stages in four fresh containers with host networking, 8 CPUs, 64 GiB,
and `/workspace/verible` as the workdir. Use the status definitions and
acceptance requirements from the case-validation contract directly; do not
weaken or redefine them here.
