# OpenFPGA Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract owns artifact ownership, script restrictions, the four-container
matrix, result fields, status meanings, and acceptance.

## Repository Profile

Repository: `lnis-uofu/OpenFPGA`

Template: `harness.repos.verilog.openfpga:template`

Workdir: `/workspace/openfpga`

Use the single `ubuntu22-gcc11-cmake` profile for every selected commit:

- image: `hwe-openfpga-ubuntu22-gcc11-cmake:v1`
- base system: Ubuntu 22.04
- compiler: GCC/G++ 11
- build tools: CMake 3.22, Make, Ninja, ccache, Bison, Flex, Tcl, and SWIG
- verification tools: Icarus Verilog/VVP, Verilator, Yosys, and Python 3.10

The profile exports `CXXFLAGS=-include limits` so historical vendored argparse
sources remain buildable with GCC 11; preserve it when adding case-specific C++
flags. Its Python virtual environment exposes system site-packages so historical
commit-owned `python3 -m pip install --user` build steps are valid. GLib
development headers are installed for VTR revisions that enable server support.

Some old bundled Catch2 headers declare a `SIGSTKSZ`-sized static array, while
Ubuntu 22.04 glibc exposes a dynamic `SIGSTKSZ`. Only when that exact compiler
diagnostic occurs, append `-DCATCH_CONFIG_NO_POSIX_SIGNALS` to `CXXFLAGS` in the
case-owned preparation before configuring the focused test target. This disables
Catch2's fatal-signal handler, not the test behavior under validation.

The selected July 2019--March 2026 history spans C++14, C++17, and C++20,
which GCC 11 supports. Dependency layout changes are handled at checkout rather
than by separate profiles. Early commits contain `vpr7_x2p` and use
`vpr_shell`; later commits use the `openfpga` shell and progressively move VPR,
Yosys, Yosys plugins, and Yosys-Slang to Git submodules. Select behavior from
the checked-out tree, not from the PR date.

## Complete Case Preparation

A case-owned `prepare_script` replaces the profile default completely. It must
perform all commit-specific configuration, generated-code setup, and builds
needed by both validation scripts. The template has already checked out the
requested base commit and attempted its commit-owned recursive submodules.
Historical VTR revisions can contain stale or incomplete nested-submodule
metadata; do not fail merely because an unused Parmys/Yosys nested checkout is
absent. Verify the exact dependency needed by the chosen target.

For modern commits, start with a focused variant of:

```bash
rm -rf build
cmake -S . -B build \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=gcc-11 \
  -DCMAKE_CXX_COMPILER=g++-11 \
  -DCMAKE_C_COMPILER_LAUNCHER=ccache \
  -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
  -DENABLE_VPR_GRAPHICS=OFF \
  -DOPENFPGA_WITH_INSTALLER=OFF \
  -DOPENFPGA_INSTALL_DOC=OFF \
  -DOPENFPGA_WITH_YOSYS=OFF \
  -DOPENFPGA_WITH_YOSYS_PLUGIN=OFF \
  -DOPENFPGA_WITH_SLANG=OFF \
  -DOPENFPGA_WITH_SWIG=OFF \
  -DOPENFPGA_IPO_BUILD=off \
  -DVTR_IPO_BUILD=off \
  -DVTR_ENABLE_SERVER=OFF \
  -DWITH_ABC=OFF
cmake --build build --target <focused-target> -- -j8
```

Add `-DVPR_ENABLE_INTERCHANGE=ON -DVTR_ENABLE_CAPNPROTO=ON` when building the
recent `openfpga` shell: OpenFPGA's own Cap'n Proto library requires the VTR
Cap'n Proto targets. Do not disable only one side. CMake safely reports many
unknown modern options as unused on old revisions, but old trees may expose
only `vpr_shell`; use `cmake --build build --target help` to discover targets.

Ubuntu's `/usr/bin/yosys` is version 0.9 and is adequate only when the exact
commit-owned synthesis script accepts it. OpenFPGA revisions with a `yosys`
gitlink pin a compatible frontend; when a real `yosys_vpr` flow rejects system
Yosys options (for example `opt -nodffe -nosdff`), build and use that checked-out
revision during case preparation:

```bash
test -f yosys/Makefile
make -C yosys config-gcc
make -C yosys -j8
test -x yosys/yosys
```

Point the flow's `yosys_path` at `/workspace/openfpga/yosys/yosys`; use the
matching built ABC or `/usr/bin/yosys-abc` according to the checked-out flow
configuration. Do not use a current external Yosys checkout: the superproject
gitlink owns this dependency epoch. If the intended behavior begins after
synthesis, a self-contained BLIF plus a Yosys-free VPR/OpenFPGA command is a
smaller valid alternative.

Preparation may build only a focused library, executable, or unit-test target
when that is sufficient for both scripts. Full `openfpga` builds are valid when
the behavior crosses libraries or drives an FPGA flow. Do not install packages,
initialize dependencies, or generate build files from `test.sh` or
`regression.sh`.

## Rebuild After Patch Application

The prepared image contains artifacts built from the base source. The local
executor applies `gold.patch` later in separate fresh containers. Each test
script must therefore run the narrow incremental rebuild required by the files
it exercises, for example:

```bash
cmake --build build --target <focused-target> -- -j8
```

A script that only executes a binary frozen into the prepared image cannot
demonstrate a C++ source fix. A script may instead compile a small temporary
driver directly against repository sources when that is the clearest focused
dynamic test, provided the driver and all other inputs are created inside the
script.

## Dynamic Verification Guidance

Prefer the smallest real behavior that distinguishes the base and gold states:

- build and execute a focused `test_*`, `read_*`, writer, parser, or assistant
  target under `build/libs/...` for library and file-format fixes;
- create a temporary C++ driver for a stable public library function and
  execute it when an aggregate OpenFPGA flow would obscure the signal;
- invoke `build/openfpga/openfpga` with a self-contained temporary command file
  for shell, architecture, fabric, bitstream, SDC, or Verilog-generation fixes;
- run one commit-owned task with
  `python3 openfpga_flow/scripts/run_fpga_task.py <task> --maxthreads 8
  --debug --show_thread_logs` when the task exists in the base tree;
- compile generated Verilog with Icarus or Verilator and execute the simulation
  when the repair concerns generated HDL or testbench behavior;
- parse dynamically generated XML, SDC, bitstream, netlist, or simulator output
  to assert semantic behavior rather than exact incidental formatting.

Do not depend on a task, architecture, benchmark, or test file introduced only
by `gold.patch`: the identical script bytes must execute on the base. Recreate
the minimal stimulus under a temporary directory when necessary. Compilation
alone is an adequate target signal only for a compilation or generated-code
defect; logic, routing, generation, and simulation changes need an executed
tool or semantic check of its generated output.

`regression.sh` must cover a related invariant that passes before and after the
patch. It cannot duplicate the target stimulus, run only `--version`/`--help`,
or rely on source-text inspection.

## Historical Traps

- The 2019 layout uses `vpr7_x2p/vpr/vpr_shell`; later layouts may emit the
  OpenFPGA shell at `openfpga/openfpga` or `build/openfpga/openfpga`. Discover
  and verify the executable produced by the exact focused target; do not
  hard-code one path across history.
- Source and build paths move from `libopenfpga/...` to `libs/...`, and early
  VPR sources may be under `vpr7_x2p` or a vendored `vpr` directory rather than
  the later `vtr-verilog-to-routing` gitlink.
- Use `cmake --build build --target help` and `git ls-tree`/`git show` evidence
  to select targets. Do not infer availability from the current branch.
- Keep OpenFPGA and VTR IPO disabled for bounded builds. Whole-program LTO can
  turn the final `openfpga` link into a long serial operation without improving
  validation fidelity.
- The flow runner creates run directories and may launch multiple jobs. Select
  one task, cap it at eight threads, and keep generated work task-local.
- Many aggregate regression scripts cover dozens of unrelated architectures.
  Use the exact task or a self-contained reproduction rather than a broad
  `basic_reg_test.sh`/`fpga_verilog_reg_test.sh` invocation.
- Yosys, proprietary simulators, and external services are not required for
  every OpenFPGA behavior. Disable unused optional integrations during CMake
  preparation. If the intended behavior genuinely requires an unavailable
  proprietary tool, classify it according to the case contract.
- Warnings from historical GCC/CMake combinations are expected. An unrelated
  warning is not the target signal and an unrelated build failure is `error`,
  not an intended base `fail`.

## Prepared Case Resources

Render a case-owned prepared image and use the supplied local executor. It
builds the prepared image and runs `base_test`, `base_regression`, `gold_test`,
and `gold_regression` in four fresh containers with host networking, 8 CPUs,
64 GiB memory, and `/workspace/openfpga` as the workdir. Apply the exact status
definitions and admission rules from the case-validation contract without
redefining or weakening them here.
