# BaseJump STL Case-Configuration Addendum

## Repository profile

Use the explicit profile `oss-sim` for every selected BaseJump STL candidate.
Its repository-level image is `hwe-basejump-stl-oss-sim:v1`, its base is
Ubuntu 24.04, and its workdir is `/workspace/basejump_stl`. The image contains
the full repository history plus the three historical PR objects needed to
reach every selected base commit.

The candidate history has one compatible open-source toolchain epoch. Of 77
unique base commits, 73 use the historical `.v` layout and four use the
post-BaseJump-2.0 `.sv` layout. Both are supported by the profile's Make,
GCC/G++, Python, Icarus Verilog, Verilator, Yosys/Z3, CMake, and Ninja tools;
choose source and include extensions from the selected commit rather than from
its date.

## Build and verification guidance

Most historical test Makefiles assume proprietary VCS and an adjacent
`bsg_cadenv` checkout. Do not invoke those paths blindly. Prefer a focused,
explicit file list and a self-contained temporary testbench created by the
test script. Useful command shapes include:

```bash
iverilog -g2012 -I "$PWD/bsg_misc" -s hwe_tb -o "$tmpdir/simv" \
  <explicit RTL dependencies> "$tmpdir/hwe_tb.sv"
vvp "$tmpdir/simv"
```

```bash
verilator --binary --timing --assert -Wno-fatal \
  -I"$PWD/bsg_misc" --top-module hwe_tb \
  <explicit RTL dependencies> "$tmpdir/hwe_tb.sv" \
  --Mdir "$tmpdir/obj_dir"
"$tmpdir/obj_dir/Vhwe_tb"
```

The newer `testing/Makefile.sim` also accepts `SIMULATOR=verilator`, but only
use an existing Make target after checking the exact base-commit file list and
ensuring it does not require VCS or `bsg_cadenv`. Icarus is quick for simple
Verilog/SystemVerilog; use Verilator when packed arrays, modern
SystemVerilog, assertions, timing, or DPI/C++ support exceed Icarus's coverage.
Yosys/Z3 may support a small formal property when simulation is not the most
direct behavioral route.

Pre-2.0 commits normally use `bsg_misc/bsg_defines.v` and `.v` sources; newer
commits normally use `bsg_misc/bsg_defines.sv` and `.sv`. Modules commonly use
macro definitions, package ordering, and directory-library lookup, so pass
the include directory and explicit dependencies in a deterministic order.
Treat simulator warnings deliberately: Verilator should generally use
`-Wno-fatal`, while behavioral failures should use an explicit `$fatal` and a
stable HWE marker so exit status and the intended signature agree.

The `imports/ramulator` and `imports/DRAMSim3` submodules are not initialized
in the repository image. Initialize only the exact submodule required by a
case, from its complete case-owned `prepare_script`. Most candidates need no
submodules. Any generated traces, C/C++ helpers, DPI libraries, or other
commit-specific products also belong in `prepare_script`, never in
`test.sh` or `regression.sh`.

## Case construction traps

- No selected candidate supplies a separate `test_patch`, although many gold
  patches add or edit files under `testing/`. Inspect those tests for intent,
  then construct independent behavior checks.
- A missing new module that merely causes compilation to fail is an error,
  not the intended fail-to-pass behavioral signal. If no executable base
  behavior can expose a new-feature patch, use the contract's evidence-backed
  non-success status.
- Avoid broad legacy regressions: many require VCS, proprietary libraries,
  external CAD setup, or long random sweeps. Exercise one repaired behavior
  in `test.sh` and a small, related invariant in `regression.sh`.
- Do not depend on exact warning wording or implementation-specific internal
  names unless the public specification makes them observable requirements.
- Keep paths derived from `git rev-parse --show-toplevel`; the prepared image
  always executes at `/workspace/basejump_stl`.

## Contract reminders

Write one complete `prepare_script` and exactly two persisted, self-contained
scripts, `test.sh` and `regression.sh`. Each script must create and remove its
own temporary testbench, stimulus, file list, generated trace, and build
directory. The local executor owns checkout, patch application, baseline
restoration, and the case-owned prepared image. Each of the four stages runs in
a fresh host-networked local container with 8 CPUs and 64 GiB at the profile
workdir.

The required matrix is base test = intended fail, base regression = pass,
gold test = pass, and gold regression = pass. Follow
`skills/repo-template/references/case-validation-contract.md`
directly for result fields, allowed result and status values, failure enums,
artifact ownership, and acceptance. Do not weaken or reinterpret those
definitions in this repository addendum.
