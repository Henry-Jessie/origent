# nextpnr Case-Configuration Addendum

This addendum extends `prompts/case_config/common_case_config_prompt.md` for
`YosysHQ/nextpnr`. The common prompt and the case-validation contract remain
authoritative, including all status definitions.

## Repository Profile

Select one existing profile explicitly:

```text
early profile: legacy-gcc9-py38-cmake
early image: hwe-nextpnr-legacy-gcc9-py38-cmake:v3
middle profile: legacy-gcc11-py310-cmake
middle image: hwe-nextpnr-legacy-gcc11-py310-cmake:v1
modern profile: gcc13-cmake
modern image: hwe-nextpnr-gcc13-cmake:v2
workdir: /workspace/nextpnr
template: harness.repos.cpp.nextpnr:template
```

The candidate pool spans August 2018 through May 2026. Across that history,
top-level CMake moved from a 3.3 minimum and C++11 to a 3.25 minimum and C++17.
The Ubuntu 20.04 early profile supplies GCC 9 and Python 3.8. Select it before
commit `8f2b707d026597018333ac60e707e5ab78c25a91`, the July 2020 conversion
from Boost.Python to pybind11. The Ubuntu 22.04 middle profile supplies GCC 11
and Python 3.10 from that conversion through the commit before
`d867019dcb0d9b428b8cec1572fdf6caa267e665`, the January 2024 C++17
transition. Use the Ubuntu 24.04 profile with GCC 13.3 and Python 3.12 when the
baseline contains the C++17 transition. All profiles provide CMake, Ninja,
Boost, Eigen, Yosys, and Icarus Verilog.

The base image contains full repository history and explicitly retains the PR
refs needed to reach the otherwise-unreachable base SHAs associated with PRs
1052 and 1510.

## Preparation

`prepare_script.sh` replaces the profile-default preparation and therefore
must be complete. A usual headless generic build is:

```bash
rm -rf build
cmake -S . -B build -G Ninja \
  -DARCH=generic \
  -DBUILD_GUI=OFF \
  -DBUILD_PYTHON=OFF \
  -DBUILD_TESTS=OFF \
  -DCMAKE_BUILD_TYPE=Release
cmake --build build --target nextpnr-generic -- -j8
```

For a patch that changes compiled C++ sources, a binary produced only by
`prepare_script.sh` is the unpatched base binary in every stage. Applying
`gold.patch` does not rebuild it automatically. Configure and optionally warm
the build in preparation, but make both persisted scripts run the narrow
incremental `cmake --build build --target <affected-target> -- -j8` (or an
equivalent focused compile) before executing it. This is required in both
scripts because gold target and gold regression run in separate fresh
containers. Otherwise the gold stages silently exercise stale base code.

Use `BUILD_PYTHON=ON` only when a real `--pre-pack`, `--pre-place`,
`--pre-route`, or `--post-route` hook is part of the validation. The profile
already contains Python and Boost.Python development support. Keep generated
code, architecture databases, configuration, and all compilation in
`prepare_script.sh`; neither persisted test script may depend on preparation
that it performs itself inconsistently across stages.

Initialize submodules only when the selected base and test route require them.
The `tests` gitlink appears in middle and recent history. Other epochs include
FPGA Interchange schema/Abseil, while recent history includes Corrosion,
GoogleTest, and Xilinx metadata gitlinks. Do not recursively initialize all
submodules merely because `.gitmodules` exists.

Architecture builds have additional commit-specific inputs:

- iCE40 uses Project IceStorm chip databases.
- ECP5 and MachXO2 use Project Trellis.
- historical Gowin uses Apicula; later Gowin is a Himbaechel uarch.
- Nexus uses Project Oxide.
- GateMate uses the Peppercorn database in recent history.
- FPGA Interchange and Himbaechel Xilinx cases can require exact schema or
  metadata revisions.

If a chosen behavioral route genuinely needs one of these, fetch/build or
initialize the exact dependency in the case-owned preparation. An unavailable
or incompatible architecture database is not an intended base-test failure.

## Focused Dynamic Verification

Prefer the narrowest executable route that directly observes the repaired
behavior. Useful patterns include:

- Generate a small JSON netlist from self-created Verilog with Yosys, run the
  checked-out `nextpnr-*` executable, and inspect nextpnr's generated JSON,
  report, FASM, placement, routing, or diagnostic output.
- For viaduct-era generic commits, use the repository's matching
  `generic/viaduct/<uarch>/synth_*.tcl` mapping and
  `nextpnr-generic --uarch <uarch>`. The artificial `example` uarch is useful
  for database-independent pack/place/route tests.
- For older generic commits, use the historical `--generic` device selector.
- To isolate JSON import/export behavior without allowing pack/place/route to
  obscure the signal, later executables support combinations such as
  `--no-pack --no-place --no-route --write <output.json>`.
- A Python-enabled generic build can create a rectangular region and constrain
  cells in a self-created `--pre-place` hook. A later hook or generated output
  must verify observable placement behavior; merely running the hook is not
  sufficient.
- Architecture packer/router cases should synthesize the smallest design that
  reaches the affected primitive or routing condition, then assert a stable
  placement, routing, timing, utilization, or error outcome.
- Focused C++ unit or integration binaries are acceptable when they execute the
  affected repository logic. Do not substitute source inspection for execution.

Parse only outputs created by the dynamic flow. It is acceptable for a wrapper
to translate an expected, stable nextpnr diagnostic into the test script's exit
status. Compilation failure, a missing database, an unrelated assertion, or a
timeout without a target-specific marker is an error, not the intended fail.

Both `test.sh` and `regression.sh` must begin with the required shebang and
strict mode, create all stimulus under a temporary directory, and remain
self-contained. A useful regression checks a nearby valid JSON form, primitive,
constraint, or small generic flow that is meaningful but distinct from the
target behavior. Avoid broad architecture CI, QoR sweeps, and stochastic tests
when a deterministic small design establishes the matrix.

## Historical Traps

- Source paths moved over time: older kernels use files directly under
  `common/`; later trees use `common/kernel`, `common/place`, and
  `common/route`. Use paths and CMake targets from the checked-out base.
- Generic architecture command-line and synthesis helpers changed. Inspect the
  checked-out executable's `--help` and the matching repository helper scripts.
- `--pack-only` in very old generic builds can still reach an intentionally
  unimplemented bitstream hook. When testing parsing, distinguish evidence that
  parsing reached the downstream flow from that unrelated terminal diagnostic.
- Yosys versions can encode signed parameters differently. Construct the
  runtime netlist form that exercises the target behavior, and assert that the
  dynamic nextpnr parser consumed it; do not treat text matching alone as the
  test.
- Do not add `"settings": {"synth": "1"}` to a handwritten minimal JSON
  module when the test expects nextpnr to materialize and re-export its ports.
  Some frontend epochs treat that setting as an already-synthesized module and
  can emit an empty runtime port set. Prefer JSON generated by the exact Yosys
  in the prepared image, then preflight the module, port, and cell keys with
  `jq` before invoking nextpnr.
- Nonzero vector offsets can otherwise look like leading padding in generated
  JSON. Check both the emitted `offset` and the runtime-produced bit-vector
  width when that is the behavior under test.
- A host-side probe against a different Yosys, Boost, compiler, or copied
  checkout is only exploratory. Before the single local-executor call, exercise
  the stimulus-generation and output-parsing commands with the same profile
  tool versions and paths that `prepare_script.sh` will place in the prepared
  image. Explicitly verify that the expected module, cell types, port names,
  and `NEXTPNR_BEL` attributes exist; a missing key is a malformed test, not a
  target fail.
- Placement and routing are seed-sensitive. Set an explicit seed and require a
  target-specific observable result. Do not label an arbitrary timeout or a
  different seed's QoR variation as the intended failure.
- The supplied distro Yosys is suitable for small generic probes but is not a
  promise of compatibility with every historical architecture flow. Build an
  exact tool revision in preparation only when evidence requires it.

## Validation and Result

Run the supplied local executor exactly once after the three scripts are ready.
It owns checkout restoration, patch application, metadata checks, the
case-owned prepared image, and the four fresh containers. Each container uses
host networking, `/workspace/nextpnr`, 8 CPUs, and 64 GiB memory.

The required matrix is base target fail with the intended signature, base
regression pass, gold target pass with the intended signature, and gold
regression pass. Use the status definitions and complete result schema from
`skills/repo-template/references/case-validation-contract.md`.
`success` is valid only when the local executor reports acceptance. Otherwise
record the evidence-backed `task_quality_issue`, `uncreatable`, or
`repo_template_needs_update` status without weakening the contract.
