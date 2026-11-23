# Yosys Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract owns artifact ownership, script restrictions, the four-container
matrix, result fields, status meanings, and acceptance.

## Repository Profile

Repository: `YosysHQ/yosys`

Template: `harness.repos.cpp.yosys:template`

Workdir: `/workspace/yosys`

Use the single `gcc12-make` profile for every selected commit:

- image: `hwe-yosys-gcc12:v1`
- base system: Ubuntu 22.04
- compiler: GCC/G++ 12
- available verification tools include Icarus Verilog, Verilator, and Z3

The selected 2017--2026 history uses the root Makefile throughout. It spans
C++11, C++17, and C++20 source epochs, all covered by GCC 12; the later root
CMake migration is outside the selected base commits. Do not invent a CMake
profile for these cases.

## Complete Case Preparation

A case-owned `prepare_script` replaces the template default completely. It must
therefore configure and build the checked-out commit before either test runs.
Use this Makefile pattern unless the selected case has a narrower demonstrated
requirement:

```bash
make config-gcc
printf 'CC := gcc-12\nCXX := g++-12\nCXXFLAGS += -include limits\n' >> Makefile.conf
make -j8
./yosys -V
```

The forced `<limits>` include is required by selected older sources that use
`std::numeric_limits` through a former transitive include. Keep it for all
cases; it is harmless for newer commits and avoids a separate legacy compiler
profile.

Older Makefiles clone their pinned ABC revision during `make`; later commits
record `abc` and other dependencies as Git submodules. The template populates
all submodules selected by the checked-out commit before building, while an
older Makefile may still clone ABC during preparation. Do not select the path
by PR date. Inspect the checked-out files and verify `abc/Makefile` when the
case uses ABC. Before creating the prepared snapshot, the template records the
checked-out ABC revision in `abc/.gitcommit`; later incremental builds therefore
use Yosys's supported source-archive path without retaining nested Git history.

For a focused case that cannot invoke `abc`, `abc9`, an FPGA synthesis flow, or
another ABC-dependent command, preparation may append `ENABLE_ABC := 0` to
`Makefile.conf` before building. Do not disable ABC when the target or regression
could exercise it.

## Rebuild After Patch Application

The prepared image contains a binary built from the base source. The executor
applies `gold.patch` later in a fresh validation container. Consequently both
`test.sh` and `regression.sh` must run `make -j8` before invoking Yosys so the
same script bytes use the current base or gold source state. A script that only
runs the binary prepared in the image cannot demonstrate a source-code fix.

Run this incremental build inside each script, after creating any temporary
stimulus that the build itself needs. Keep the actual behavioral command
focused; do not replace a targeted test with repository-wide `make test`.

## Dynamic Verification Guidance

Most selected fixes can be checked with a small self-contained Verilog,
SystemVerilog, RTLIL, or Yosys command script created under `/tmp` by the test
script. Useful command patterns include:

- `./yosys -Q -p 'read_verilog ...; proc; ...'` for frontend and pass behavior;
- `sim`, `sat`, `equiv_*`, or `select -assert-count` for executable assertions;
- a focused existing `tests/<area>` runner when it has no unrelated aggregate
  failures;
- Icarus Verilog or Verilator on generated netlists when simulation is the
  clearest observable signal;
- `yosys-smtbmc` with Z3 for a narrow formal property;
- `timeout` around a known termination or deadlock regression such as an ABC
  subprocess interaction.

Create all temporary HDL, Yosys scripts, ABC scripts, expected data, and test
drivers inside `test.sh` or `regression.sh`. Do not depend on a test file added
only by the gold patch, because the base container must execute identical test
bytes. Test outcomes must come from Yosys execution, compilation, simulation,
or formal verification, not from inspecting source text or repository changes.

Compilation alone may expose a compiler or generated-backend defect when the
PR's observable failure is invalid generated code. For synthesis and
optimization fixes, prefer an executable assertion about the resulting cells,
behavior, or termination over a log substring.

`regression.sh` must exercise a related behavior that is expected to remain
valid on both base and gold states. It cannot repeat the target stimulus or only
run `./yosys -V`.

## Historical Traps

- Select Makefile behavior from the checked-out commit. Branch-based candidate
  bases mean the ABC submodule transition is not a strict date boundary.
- A test using ABC must confirm the pinned or submodule ABC executable is
  available; an unrelated network or submodule failure is an environment error,
  not the intended fail-to-pass signal.
- Some architecture tests depend on vendor tools or Verific. Prefer an
  open-source Yosys-level assertion when the gold patch permits one; classify a
  genuinely proprietary-only task according to the case contract.
- Existing aggregate test scripts may run many unrelated cases. Invoke the
  narrow script or reproduce its dynamic stimulus in a self-contained test.
- Generated headers and backend sources are Makefile dependencies. Let the
  incremental `make -j8` run after patch application rather than manually
  predicting which object files need rebuilding.

## Prepared Case Resources

Render a case-owned prepared image and use the local executor. It supplies four
fresh containers with host networking, 8 CPUs, 64 GiB memory, and
`/workspace/yosys` as the workdir. Apply the status definitions and acceptance
rules from the case-validation contract without redefining them here.
