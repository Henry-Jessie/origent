# Xilinx/XRT Case Addendum

## Repository Profile

Use the explicit profile `ubuntu22-gcc11-cmake` and repository-level image
`hwe-xrt-ubuntu22-gcc11-cmake:v13`.  The workdir is `/workspace/xrt`.

The selected candidates span June 2018 through May 2026.  Inspected baselines
use C++11 in 2018, C++14 in 2020-2021, and C++17 by 2023.  Ubuntu 22.04's GCC
11, CMake 3.22, Ninja, Make, Python 3, Boost, OpenCL headers, libdrm, protobuf,
RapidJSON, OpenSSL, libelf/libdw, LibXml2, userspace static-probe headers, and
Linux development headers cover those
native layouts without a demonstrated compiler incompatibility, so this is one
broad profile rather than date-only profiles.

Recent commits may have `.gitmodules`: the QDMA gitlink appears by the 2023
representative baseline and several AIE/XDP/support gitlinks exist by 2026.
Initialize only the submodules required by the selected commit and target.  Do
that in the complete case-owned `prepare_script`, after the template has checked
out `base_sha`; include every gitlink required unconditionally by that commit's
CMake graph even when the changed source does not use it directly. If a selected
gitlink contains its own `.gitmodules`, initialize it with `git submodule update
--init --recursive`; AIEBU revisions that embed `lib/aie-rt` require this nested
checkout. Do not assume old commits have submodules.

## Build and Verification Routes

XRT is primarily a CMake C/C++ project.  Historical trees configure from `src`:

```bash
cmake -S src -B build/hwe-case -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DXRT_NATIVE_BUILD=yes \
  -DXRT_STATIC_BUILD=OFF \
  -DXRT_ENABLE_DKMS=OFF \
  -DXRT_ENABLE_HIP=OFF
cmake --build build/hwe-case --target <focused-target> -- -j8
```

Unknown `-DXRT_*` variables can be omitted for an old baseline.  Prefer a
focused target over `build/build.sh`, which can build packages, drivers, edge
artifacts, and firmware unrelated to the behavior under test.  Useful
hardware-independent routes include:

- Build and execute `xclbinutil`, then drive it with temporary JSON, XML, CBOR,
  ELF, or xclbin inputs created inside the test script.  Several eras also
  expose xclbinutil tests through CTest or scripts below
  `src/runtime_src/tools/xclbinutil/unittests`.
- Compile a focused C++ harness against parser, archive, UUID, configuration,
  report-formatting, or utility sources.  Stub device-query boundaries where
  the production code already exposes an interface; exercise the real changed
  implementation dynamically.
- For a driver or scheduler change, compile a narrowly scoped userspace unit
  harness with explicit kernel-interface mocks only when the changed function's
  behavior can be observed without real FPGA hardware.  A compile-only check is
  not a target behavioral signal.
- Run a focused CTest entry when it directly exercises the changed behavior.
  Inspect `ctest --test-dir <build-dir> -N` before selecting a test name because
  suites and target names changed over the repository history.

Use `ccache` and `-j8`.  Keep generated inputs and harness sources in a temporary
directory created by each persisted test script.  The same `test.sh` bytes must
produce an exact target-failure marker on the base image and an exact
target-pass marker after `gold.patch`; `regression.sh` must independently run
meaningful related behavior and pass in both states.

When the candidate changes compiled source, both base and gold executions must
run the same focused incremental build (for example,
`cmake --build <configured-dir> --target xclbinutil -- -j8`) inside the persisted
test script before invoking the binary.  A binary compiled only in
`prepare_script` still contains base code after the executor applies
`gold.patch`; using it unchanged makes gold validation meaningless.  The
prepare script should configure the build tree, generate dependencies, and may
prime compilation, while the tests own the final identical rebuild that makes
each fresh container's current patch state executable.

## Historical Traps

- The source root is normally `src`, even after a top-level `CMakeLists.txt`
  appears.  Do not assume a root-level CMake entry exists in 2018-2021.
- XRT's full dependency helper also installs packaging, documentation, DKMS,
  and optional HIP dependencies.  The repository image already supplies the
  durable native build set.  Add only a genuinely commit-specific missing
  dependency in `prepare_script`.
- The profile exports `XILINX_XRT=/workspace/xrt`, supplies historical
  `boost/detail/endian.hpp` including the legacy `BOOST_BYTE_ORDER` definition,
  root-level `ocl_icd.h` compatibility, and routes
  the generated `ocl-icd 2.2.11` dispatch header, and routes `g++` through the
  profile's `<limits>`/`<stdexcept>` plus historical nonnull and deprecation
  warning compatibility wrapper. Do
  not recreate these fixes in a Case script or replace the compiler with
  `/usr/bin/g++`.
- A Case that downloads the header-only ROCm HIP source archive must create
  `include/hip/hip_version.h` after extraction because the upstream source tarball
  does not contain this generated installed header. The Profile preloads the
  matching ROCm 6.1.2 `amd_detail` header tree from `ROCm/clr`; preserve that
  directory when extracting the generic HIP archive. Define the pinned release's
  major, minor and patch macros before configuring `xrt_hip`.
- Code paths using XRT's module loader resolve the PCIe shim from
  `$XILINX_XRT/lib/libxrt_core.so.2`. If a focused build executes such a path,
  build `xrt_core` in addition to the changed target and create that library
  layout in the prepared image; `LD_LIBRARY_PATH` alone does not satisfy the
  module loader's installation-root lookup.
- An in-tree harness that includes XRT public headers must compile with
  `-DXRT_BUILD` and include the configured build's `gen` directory so
  `xrt/detail/abi.h` resolves the generated `version.h`. CMake's unversioned
  `libxrt_coreutil.so` output is a symbolic link; library discovery must accept
  both regular files and symbolic links. Use an absolute RPATH or
  `LD_LIBRARY_PATH` when the harness later executes from a temporary directory.
- Old trees use `src/runtime_src/tools/xclbin`; newer trees use
  `src/runtime_src/tools/xclbinutil`.  Inspect the selected checkout before
  naming a target or binary.  The profile narrowly demotes GCC 11 diagnostics
  for `range-loop-construct` and `deprecated-copy` because old XRT makes newer
  warnings fatal; do not replace those scoped flags with a blanket `-w`.
- Early xclbin CMake files force `Boost_USE_STATIC_RUNTIME=ON`, which rejects
  Ubuntu's static program-options library because it uses the shared C runtime.
  For those exact trees, normalize that CMake setting to `OFF` in preparation;
  a command-line cache value is overwritten by the repository file.
- Do not run FPGA validation examples, device scans, flashing commands, kernel
  module insertion, or tests that require `/dev/dri`, sysfs devices, Xilinx
  tools, an FPGA board, or a platform xclbin.  Classify a PR as a task-quality
  issue if its behavior cannot be isolated from physical hardware.
- Do not use patch contents, repository diffs, or static source inspection as
  the pass/fail oracle.  Static inspection may guide test design only.
- `prepare_script` owns checkout-specific configuration, submodule setup,
  dependency generation, and any build priming.  `test.sh` and `regression.sh`
  remain self-contained executions, may perform the focused incremental build
  needed for dynamic verification, and must not perform dependency preparation
  or patch operations.

## Local-Docker Contract

The worker must render a case-owned prepared image from the selected profile and
its complete `prepare_script`, then use the supplied local executor.  Each of
`base_test`, `base_regression`, `gold_test`, and `gold_regression` runs in a
fresh local Docker container with host networking, `8 CPU`, `64Gi`, and workdir
`/workspace/xrt`.

The required matrix is base test fail with the intended signature, base
regression pass, gold test pass with the intended signature, and gold regression
pass.  Follow `references/case-validation-contract.md` directly for the result
schema, enum values, failure stages, status definitions, mechanical acceptance,
and independent reverify requirements.
