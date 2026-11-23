# Xilinx/mlir-aie Case Configuration

Use the sole repository profile, `gcc12-exact-llvm`, for every selected base
commit. Its repository-level image is
`hwe-mlir-aie-gcc12-exact-llvm:v3`, and its workdir is
`/workspace/mlir-aie`.

## Profile evidence and build layout

The selected candidate history runs from 2021 through 2026. Throughout that
history the useful host-side verification flow is C++ MLIR built with CMake and
Ninja, using the exact LLVM revision recorded in `utils/clone-llvm.sh` and lit or
focused tool invocations for tests. Before the repository began publishing MLIR
wheels, that exact LLVM revision must be built from source. Later commits expose
`utils/clone-llvm.sh --get-wheel-version` and publish the matching `mlir` wheel.
The profile helper supports both layouts under one GCC 12 / Python 3.10 base, so
there is no durable incompatibility that warrants a second profile.

The image provides GCC/G++ 12, Clang/LLD 14, CMake 3.31, Ninja, ccache, Python,
Boost, libelf, OpenSSL, UUID, and the common LLVM build libraries. It contains the full
repository history and the otherwise-unadvertised selected base object for PR
1540. It does not initialize all submodules. The preparation helper initializes
only `cmake/modulesXilinx`, `third_party/bootgen`, `third_party/aie-rt`, and
`third_party/aie_api` when those configure-required gitlinks exist; old commits
use a temporary clone of the same CMake-module repository. Recent non-Python
builds also generate the trace-event database required by C++ utility targets.

## Complete case-owned preparation

Every case must supply a complete `prepare_script` beginning with the required
bash prologue. For the usual host-side C++ tools, use:

```bash
#!/usr/bin/env bash
set -euo pipefail

cd /workspace/mlir-aie
/usr/local/bin/hwe-mlir-aie-prepare aie-opt aie-translate
test -x build/bin/aie-opt
test -x build/bin/aie-translate
test -x llvm-install/bin/FileCheck
```

The helper reads the checked-out commit's exact LLVM pin, selects its published
MLIR wheel when the commit supports `--get-wheel-version`, otherwise builds that
revision from source, configures mlir-aie without proprietary compiler or host
runtime requirements, preserves the wheel's native `mlir/` prefix, and builds
the requested Ninja targets. A wheel is rejected when the selected source
depends on `MLIRCopyOpInterface` but the wheel does not export that CMake target.
With Python bindings disabled, the helper supplies the compatibility-only
`AIEPythonModules` target required by repository test aggregates. Add all targets
needed by both persisted scripts in the one helper invocation. Do not invoke the
helper separately from `test.sh` or `regression.sh`.

The source-LLVM fallback also keeps MLIR Python bindings disabled unless the
case explicitly exports `HWE_MLIR_AIE_ENABLE_PYTHON=ON`. A Python-binding case
must install that LLVM revision's pybind11/nanobind requirements during its own
preparation before invoking the helper.

For a case that genuinely requires the repository's Python bindings, the
preparation script may install that commit's compatible Python requirements,
export `HWE_MLIR_AIE_ENABLE_PYTHON=ON`, and request the corresponding CMake
targets. Keep those dependency choices in the case because requirement files and
binding layouts change across history. Do not initialize hardware, board, aie-rt,
bootgen, or aie_api submodules unless the selected behavior demonstrably needs
them.

## Focused verification patterns

Prefer host-only compiler behavior that is observable with the checked-out
commit's tools:

- Create a temporary `.mlir` input inside each script, then run
  `build/bin/aie-opt` with the focused pass and check diagnostics, exit status,
  or transformed IR.
- Use `llvm-install/bin/FileCheck` for stable structural output checks. `grep`
  may check a narrowly scoped dynamic diagnostic or tool output when it does not
  inspect repository source.
- Use `build/bin/aie-translate` for translation behavior, and request any other
  tool target explicitly during preparation.
- Because the executor applies `gold.patch` after the prepared image is built,
  each persisted script may incrementally rebuild the exact executable or
  library target it runs (for example, `cmake --build build --target aie-opt --
  -j8`). Configuration, dependency installation, and generated-code setup still
  belong exclusively in `prepare_script`.
- A focused existing lit test can help discover a command, but each persisted
  script must create its own input and must not rely on a test file added by the
  gold patch.
- For Python behavior, create temporary input/module data inside the script and
  execute it against the prepared bindings. Do not decide from Python source
  text.

The main suite entry points across history include `check-aie`, older
`check-tutorials` and `check-reference-designs`, and newer programming-guide or
exercise targets. Use them for exploration only when useful; the final scripts
should remain proportional and focused.

## Historical and dependency traps

- Do not use the clone's current LLVM version for an old base. MLIR APIs change
  frequently, and the pin in the selected commit is authoritative.
- Some LLVM 23-era commits use `VectorOfNonZeroRankOf` without directly
  including MLIR's common type constraints; the profile helper adds that
  guarded direct include before configuration and serializes the generated
  event/AIEVec TableGen prerequisites before the parallel tool build.
- Historical AIEVec sources with `AffineMap::compose({0})` receive the exact
  upstream GCC 12 compatibility form `compose(ArrayRef<int64_t>{0})` before
  configuration.
- Pre-wheel commits that unconditionally add `python/` are guarded by
  `HWE_ENABLE_REAL_PYTHON`; the default non-Python route skips that subtree and
  supplies only the aggregate compatibility targets. Python cases must opt in
  explicitly as described above.
- Historical SSH GitHub submodule URLs are rewritten to HTTPS by the Profile
  before `bootgen` or other required submodules are initialized.
- Pre-wheel commits require the source-build path and take materially longer.
  A source build is preparation, not part of either test's 1,200-second budget.
- CMake requires `cmake/modulesXilinx` in most middle/recent commits, while early
  commits expected a sibling `cmakeModules` checkout. The profile helper handles
  this distinction.
- Vitis, XChessCC, XRT, NPU drivers, AIE hardware, Peano, and board images are not
  assumed present. Prefer host-side dialect, pass, verifier, parser, translation,
  or Python behavior. Do not fake hardware success. Record the contract status
  supported by evidence when a patch is only observable on unavailable hardware.
- Runtime, Python, and wheel requirement files changed repeatedly. Install only
  the selected commit's needed requirements in `prepare_script`; do not blindly
  install requirements from another epoch.
- `test.sh` and `regression.sh` must not reconfigure the repository, install
  dependencies, apply patches, reset commits, or consult source/diff state for a
  verdict. Limit any compile step to the exact target required by the dynamic
  test.

## Validation requirements

Write exactly `test.sh` and `regression.sh`, both self-contained and using
`#!/usr/bin/env bash` plus `set -euo pipefail`. `test.sh` must dynamically expose
the repaired behavior: intended failure on base and pass on gold.
`regression.sh` must exercise meaningful related behavior and pass in both
states. Emit stable, parseable markers when practical.

The local executor owns checkout, the case-owned prepared image, patch
application, and four fresh containers. It must observe:

| Stage | Expected |
|---|---|
| `base_test` | intended `fail` with the selected failure signature |
| `base_regression` | `pass` |
| `gold_test` | `pass` with the selected pass signature |
| `gold_regression` | `pass` |

Use local Docker with host networking, the profile workdir, and `8 CPU / 64Gi`
for every validation container. Follow
`skills/repo-template/references/case-validation-contract.md`
directly for artifact ownership, the complete result schema, allowed result
values, status definitions, failure stages, and acceptance. Generation alone is
not acceptance; independent local-Docker re-verification must also pass.
