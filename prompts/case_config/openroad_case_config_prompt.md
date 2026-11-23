# OpenROAD Case-Configuration Addendum

This addendum covers `The-OpenROAD-Project/OpenROAD`. The common Case prompt and
the HWE case-validation contract remain authoritative for ownership, scripts,
statuses, result fields, timeouts, and acceptance.

## Profiles and selection

The repository template is `harness.repos.verilog.openroad:template`; its workdir
is `/workspace/openroad`.

- `legacy-ubuntu20-cmake39` uses
  `hwe-openroad-legacy-ubuntu20-cmake39:v4`. Select it for baselines before
  commit `94e917310d13b1ea993a28e27411da946db58d86` (the July 2021 Boost 1.76
  compatibility change). This epoch uses system Boost 1.71 and includes
  historical repositories with up to seven exact submodules.
- `legacy-ubuntu20-boost186-cmake39` uses
  `hwe-openroad-legacy-ubuntu20-boost186-cmake39:v1`. Select it when the
  baseline contains the Boost compatibility commit but predates
  `5418ec083021834a67a86ebf9a93cb14bc233a47` (the March 2023 move from
  CMake 3.9 to 3.16). This profile retains the upstream image's complete Boost
  1.86 component family.
- `modern-ubuntu22-cxx17` uses `hwe-openroad-modern-ubuntu22-cxx17:v4`.
  Select it when the baseline contains `5418ec083021834a67a86ebf9a93cb14bc233a47`
  but predates `1dc61618a7a6668855b18efa285aeb8222a8cde5`, the November 2025
  C++20 transition.
- `current-ubuntu24-cxx20` uses `hwe-openroad-current-ubuntu24-cxx20:v2`.
  Select it when the baseline contains the C++20 transition commit. Baselines
  after May 2026 may also contain the `third-party/slang-elab` gitlink.

Use `git merge-base --is-ancestor <boundary> <base_sha>` to resolve a boundary;
do not infer a profile solely from a PR number. The four profiles pin immutable
OpenROAD development-image manifests selected from the upstream-supported OS
epochs. Every base image contains a full-history clone, and preparation checks
out and initializes the exact gitlinks of the selected commit.

## Build and preparation

OpenROAD is primarily a C++ CMake project even though HWE classifies these cases
under Verilog. Candidate history spans CMake 3.9/3.16, C++11/17/20, Tcl/SWIG,
Boost, Eigen, Lemon, spdlog, Qt, OR-Tools, OpenSTA, ABC, and (recently)
Slang/Yosys elaboration dependencies. Do not assume that a current checkout's
test registration or directory names exist in an old baseline.

The case-owned `prepare_script` must be complete. In the usual case it should
invoke:

```bash
/usr/local/bin/hwe-openroad-prepare
```

The helper synchronizes and initializes exact submodules, creates a clean
release Ninja build with ccache, builds the `openroad` target, records the
executable in `/opt/repoenv/openroad_bin.txt`, and performs a startup probe.
Pass explicit additional CMake targets only when a C++ unit test genuinely
needs them. Do not check out a commit, apply the gold patch, or make pass/fail
decisions in preparation. Keep all generated build state in `build/`.

Because the executor applies C++ patches after the prepared image is built,
both `test.sh` and `regression.sh` should run
`cmake --build build --target openroad -- -j8` before invoking the binary.
This is a no-op against the prepared base and incrementally recompiles gold
changes. The image persists the historical Tcl include path needed by those
fresh-container rebuilds.
The two legacy images use the Ubuntu 20.04 system spdlog/fmt family. The early
legacy image uses Boost 1.71, while the later legacy image uses Boost 1.86; the
modern image pins the repository's spdlog 1.8.1 family. The current image uses
the complete Ubuntu 24.04 system Boost family instead of mixing `/usr/local`
headers with OR-Tools component packages. Legacy preparation normalizes the
historical `find_package(SWIG REQUIRED 3.0)` argument order while retaining the
pinned SWIG 4.0.1 generator. It also redirects the retired PDNSim SuperLU fork
to `xiaoyeli/superlu`, which contains the exact historical gitlink objects, and
propagates the old static OpenSTA CUDD dependency into the final executable.
Legacy and modern images provide Flex C++ headers and yaml-cpp; the helper
supplies the historical OpenSTA Flex include path explicitly.

## Dynamic verification routes

Prefer a small behavioral test over a broad flow:

- For Tcl integration behavior, have each persisted script create its own Tcl,
  Verilog, LEF, DEF, Liberty, or SDC stimulus under `mktemp -d`, then run
  `"$(cat /opt/repoenv/openroad_bin.txt)" -no_splash -no_init -exit <script>`.
  Repository test helpers and compact fixture files may be referenced when they
  are unchanged inputs, but any new case-specific stimulus must be created by
  the script itself.
- Historical module runners live under `src/<module>/test/regression` and the
  top-level Tcl runner is `test/regression`. Older runners accept a test name as
  a positional glob; CMake/CTest registrations become common in the modern
  epoch. Inspect the selected baseline before choosing a command.
- For C++ unit behavior, build the exact registered test target during
  preparation and execute that binary or use a narrowly filtered `ctest -R`
  command. CMake target names and the later dual CMake/Bazel registration differ
  by epoch.
- Parse simulator/tool stdout, generated reports, DEF/Verilog output, or other
  runtime artifacts. Do not use source inspection, Git state, or patch contents
  as the test oracle.

The focused `test.sh` must expose the behavior fixed by the supplied patch: the
base run must exit nonzero with the exact target-failure signature, and the gold
run must exit zero with the exact target-pass signature. `regression.sh` must
exercise meaningful adjacent behavior and pass in both states. Both scripts
must create temporary case-specific inputs internally and clean them with a
trap; they cannot rely on a test file introduced only by `gold.patch` already
being present.

## Historical traps

- Submodule topology changes materially: the oldest candidates have OpenSTA,
  OpenDB, Flute, RePlAce, ioPlacer, OpenDP, and FastRoute gitlinks; 2022 onward
  generally has OpenSTA and ABC; May 2026 adds Slang/Yosys elaboration. Always
  let the preparation helper initialize only the selected commit's gitlinks.
- The legacy image pins SWIG 4.0.1 because SWIG 4.3 generates invalid move
  bindings for pre-2020 non-const-reference APIs. Do not replace that generator
  inside case preparation.
- The legacy helper owns the guarded FindSWIG syntax normalization and the exact
  PDNSim SuperLU URL redirect. The selected legacy base image owns its Boost
  family. Do not repeat or override these compatibility operations in a
  Case-owned prepare script.
- Paths were renamed (`src/OpenSTA` to `src/sta`, `src/resizer` to `src/rsz`,
  and several tool directories). Inspect the baseline tree before composing
  commands.
- OpenROAD's checked-in `.ok`, `.defok`, `.vok`, and similar golden files often
  change in the same PR. Merely invoking an existing regression can pass on
  both base and gold because each patch state sees its matching golden file.
  Construct an independent behavioral assertion with stable expected markers.
- Avoid candidates whose only functional change is a gitlink update unless the
  supplied parent patch plus exact submodule objects can produce the required
  behavior; the local executor applies only the supplied parent `gold.patch`.
- GUI, large design-flow, distributed-routing, and QoR-only changes may require
  displays, large external PDKs, services, or unstable numeric thresholds.
  Prefer headless, deterministic unit/Tcl routes and classify a genuinely
  unsuitable PR according to the contract rather than weakening the signal.
- Release and Debug behavior can differ. The template intentionally prepares a
  release build; do not silently switch modes between the four stages.

## Validation and results

The local executor must render a case-owned prepared image and run all four
stages in four fresh local Docker containers using host networking, `8 CPU`,
`64Gi`, and `/workspace/openroad`. Copy its observed results, signatures, image,
workdir, and log paths into `result.json`. Use the status definitions from
`references/case-validation-contract.md` exactly. Generation without the
required base-test fail, base-regression pass, gold-test pass, and
gold-regression pass matrix is not success.
