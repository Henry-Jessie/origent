# VTR Repository Case Addendum

Use the authoritative status definitions and artifact rules in
`skills/repo-template/references/case-validation-contract.md`.
This addendum only describes repository-specific profile selection and practical
verification routes for `verilog-to-routing/vtr-verilog-to-routing`.

## Profiles and workdir

The template import path is
`harness.repos.cpp.vtr_verilog_to_routing:template`. Both profiles use
`/workspace/vtr-verilog-to-routing`.

- `legacy-gcc9-cmake` (`hwe-vtr-legacy-gcc9-cmake:v1`, Ubuntu 20.04): select
  when the base `CMakeLists.txt` has no `CMAKE_CXX_STANDARD` or requests C++14,
  and the base has no required gitlinks. The selected candidates in this epoch
  use CMake 2.8.12 through 3.9 and predate the durable C++17/submodule transition.
- `modern-gcc12-cmake` (`hwe-vtr-modern-gcc12-cmake:v1`, Ubuntu 22.04): select
  when the base requests C++17 or C++20, or contains required gitlinks. The
  selected candidates in this epoch use CMake 3.16 and may require Catch2,
  Sockpp, EZGL, Yosys, Yosys-Slang, yaml-cpp, or libsdcparse submodules.

Do not select by PR number alone. Inspect the supplied base commit's top-level
`CMakeLists.txt`, `.gitmodules`, and gitlinks in the normalized clone. GCC 12
supports both the C++17 and C++20 candidates; they do not need separate profiles.

## Build and preparation

VTR is a CMake project driven by the root Makefile. Use the Makefile wrapper,
normally with `make -j8 <target>` and optional `CMAKE_PARAMS=...`. CMake state is
sticky, so the case-owned `prepare_script` should remove `build/` before changing
configuration. Build every binary needed by both scripts during preparation;
the test scripts must not install dependencies or configure the repository.

The template supplies GCC/G++, CMake, Make, Ninja, Bison, Flex, Python/venv,
Tcl/SWIG, GTK/X11, TBB, Eigen, Cap'n Proto, Boost, Icarus Verilog, Verilator,
Graphviz, and the Parmys/Yosys system libraries. It conditionally initializes
submodules only when the checked-out commit has `.gitmodules`. If a historical
Python flow needs `requirements.txt`, create `.venv` and install the commit's
requirements in `prepare_script`; invoke the scripts with `.venv/bin/python`.

Useful focused build targets include `vpr`, `test_vpr`, `test_vtrutil`,
`test_archfpga`, `test_fasm`, and, in old trees, Odin targets under `ODIN_II/`.
Target names and binary paths changed over time, so confirm them from the base
commit's generated build graph during preparation. Common binary locations are
`build/vpr/vpr`, `build/vpr/test_vpr`, `build/libs/libvtrutil/test_vtrutil`, and
`build/utils/fasm/test_fasm`.

## Dynamic verification routes

Prefer one small route that directly exercises the repaired behavior:

- Run a focused Catch2 test case or tag from the appropriate unit-test binary.
- Run VPR on a tiny BLIF/EBLIF plus architecture XML created in a temporary
  directory and assert on its exit status and generated report/netlist output.
- Run one named task with `vtr_flow/scripts/run_vtr_task.py`, then parse the
  generated task result rather than comparing broad unrelated regressions.
- For historical Odin changes, create a compact Verilog design and stimulus in
  a temporary directory, run the built Odin flow, and inspect simulator or
  synthesis output.
- For command-line or parser fixes, execute the real built tool on temporary
  inputs and validate its diagnostics or output artifact.

Each `test.sh` and `regression.sh` must create temporary inputs with `mktemp -d`
and remove them with a trap. It may inspect output produced by that execution,
but it may not infer the answer from repository source, diffs, patches, or task
metadata. Emit distinct parseable markers where practical.

## Historical traps

- The source directory was named `ODIN_II` in older candidates and `odin_ii` in
  newer ones. Never hard-code one spelling without checking the selected base.
- Pre-2019 bases may leave the compiler standard at its default. Keep those on
  the GCC 9 profile; a modern compiler default can expose unrelated failures.
- A handful of July 2017 bases predate an upstream Tatum setup/hold type fix and
  cannot build the unrelated VPR target. Their selected cases are Odin changes;
  build and exercise `odin_II` instead. Do not classify that known source-state
  mismatch as a missing system dependency.
- The C++ standard moved to C++17 in November 2022 and C++20 in January 2025.
- Submodules begin appearing in selected candidates after the C++17 transition
  and grow from Catch2/Sockpp to the Parmys/Yosys stack. Do not initialize them
  for no-submodule legacy commits, and do not silently skip them when the chosen
  modern target needs them.
- Graphics and IPO/LTO are unnecessary for most focused headless cases. Disable
  them in preparation when they add unrelated build cost, for example with
  `CMAKE_PARAMS="-DVPR_IPO_BUILD=off -DVPR_USE_EZGL=off"`. Disable Parmys only
  when the target behavior does not exercise synthesis.
- Regression task layouts, Python entry points, golden-result formats, and unit
  binary names vary across the nine-year history. Verify the selected base
  rather than borrowing a current-tree command.
- Do not use a changed golden-results text file alone as the target oracle.
  Exercise the repaired computation and check a runtime-produced value or
  diagnostic.

## Case validation

Supply a complete case-owned `prepare_script`, `test.sh`, and `regression.sh`.
The target test must show the intended fail-to-pass signal, while the related
regression must pass in both states. The local executor owns checkout, snapshot
restoration, patch application, and four fresh containers. Use the supplied
case-owned image and build-context paths; every container must use host
networking, the template workdir, 8 CPUs, and 64 GiB.

Run and record all four contract stages: base test fails with the intended
signature, base regression passes, gold test passes with the intended signature,
and gold regression passes. Use the contract's exact `success`,
`task_quality_issue`, `uncreatable`, and `repo_template_needs_update` meanings;
generation without independent reverify is not acceptance.
