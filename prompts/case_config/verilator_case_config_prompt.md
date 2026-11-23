# Verilator Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract owns artifact ownership, script restrictions, the four-container
matrix, result fields, status meanings, and acceptance.

## Repository Profile

Repository: `verilator/verilator`

Template: `harness.repos.cpp.verilator:template`

Workdir: `/workspace/verilator`

Use the single `gcc12-autotools` profile for all selected commits:

- image: `hwe-verilator-gcc12:v1`
- base system: Ubuntu 22.04
- compiler: GCC/G++ 12
- parser generator: Bison 3.5.1 under `/opt/bison-3.5.1`
- available optional verification libraries include SystemC and Z3

All 941 unique selected base commits retain the root `configure.ac` build
entry. GCC 12 covers their C++ language epochs. The repository regression
driver changes from Perl to Python during the selected history, but that does
not require a second build profile.

## Complete Case Preparation

A case-owned `prepare_script` replaces the template default completely. It
must configure and build the checked-out commit before either test runs. Use
this pattern unless the selected case demonstrates a narrower requirement:

```bash
unset VERILATOR_ROOT
autoconf
./configure CC=gcc-12 CXX=g++-12
make -C src -j8 opt
./bin/verilator --version
```

Do not set `VERILATOR_ROOT` while building or running the worktree binary. The
`bin/verilator` wrapper derives the matching source root and invokes the binary
under `bin/`.

## Rebuild After Patch Application

The prepared image contains Verilator built from the base source. The executor
applies `gold.patch` later in a fresh validation container. Both `test.sh` and
`regression.sh` must therefore run `make -C src -j8 opt` before invoking
Verilator. This incremental build regenerates the parser and rebuilds changed
compiler or runtime objects. Running only the binary already present in the
prepared image cannot demonstrate a source-code fix.

The earliest selected source predates Verilator's Bison 3.7 generated-header
compatibility directive. The image therefore puts Bison 3.5.1 first on `PATH`;
Ubuntu's Bison 3.8 remains available as `/usr/bin/bison` but must not replace
the pinned default. The `src` `opt` target exists at all selected base commits
and builds the executable used by normal case validation. A case that
specifically targets the debug or coverage executable must add that target
explicitly.

## Dynamic Verification Guidance

Create every HDL input, C++ driver, data file, and expected-output file inside
`test.sh` or `regression.sh`, normally under `/tmp`. Do not depend on a test
file introduced by the gold patch, because the base and gold containers must
execute identical script bytes.

For parser, elaboration, warning, crash, and linking fixes, a focused command
such as `./bin/verilator --lint-only --top-module top /tmp/case.sv` often gives
the clearest observable result. For code-generation or runtime fixes, generate
a model with `--cc`, compile it through the generated `V<top>.mk`, and execute
the resulting program. Prefer this portable flow for older commits; later
conveniences such as `--binary` and timing options are not available throughout
the selected history.

A narrow repository regression can be used when it works at the checked-out
epoch, but the driver name is historical: older commits use
`test_regress/driver.pl`, while newer commits use `test_regress/driver.py`.
Avoid repository-wide regression runs. Compilation alone is sufficient only
when the PR's observable defect is a parser, elaboration, compiler crash, or
invalid generated-C++ failure. Runtime and scheduling changes require an
executed model or another behavioral check.

`regression.sh` must exercise a related behavior that is expected to pass on
both base and gold states. It cannot repeat the target stimulus or only print
the Verilator version.

## Historical Traps

- Verilator warnings can affect the process exit code. Select warning flags
  deliberately and assert the intended behavior rather than matching an
  unrelated warning line.
- Keep `/opt/bison-3.5.1/bin` first on `PATH`; early 2020 sources do not build
  with Bison 3.7 or newer.
- Re-run `make -C src -j8 opt` after applying the patch. Grammar changes under
  `src/verilog.y` need a regenerated parser.
- Do not assume `--binary`, `--timing`, or the Python regression driver exists
  at older commits.
- A lint-only check does not validate a runtime-library or generated-model
  defect. Compile and execute the generated model for those cases.
- Test outcomes must come from Verilator execution, generated-code compilation,
  or simulation, not from source-text or patch inspection.

## Prepared Case Resources

Render a case-owned prepared image and use the local executor. It supplies four
fresh containers with host networking, 8 CPUs, 64 GiB memory, and
`/workspace/verilator` as the workdir. Apply the status definitions and
acceptance rules from the case-validation contract without redefining them
here.
