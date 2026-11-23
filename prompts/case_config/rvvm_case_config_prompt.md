# LekKit/RVVM Case-Configuration Addendum

This addendum is repository-specific guidance for `LekKit/RVVM`. The common
Case prompt and `skills/repo-template/references/case-validation-contract.md`
remain authoritative for artifact ownership, script rules, result fields,
status definitions, the four-stage matrix, and acceptance.

## Repository Profile

Use the explicit profile `host-gcc11` for every admitted RVVM candidate.

- Repository-level image: `hwe-rvvm-host-gcc11:v1`
- Workdir: `/workspace/rvvm`
- Base: Ubuntu 22.04, GCC 11.4, Clang 14, GNU Make 4.3, CMake 3.22
- Additional tools: Ninja, GDB, Valgrind, RISC-V Linux and bare-metal GCC,
  QEMU user mode, device-tree compiler, and network diagnostics
- Available development libraries: X11/Xext/XCB, Wayland/xkbcommon,
  SDL2, and ALSA

One profile covers the 24 selected base commits from May 2021 through April
2026. The repository moved from a legacy Makefile, through a Make+CMake
layout, to an overhauled Makefile plus `project.mk` in June 2025, but all
epochs build with the profile's durable host toolchain. There are no
submodules or pinned dependency lockfiles that require a second profile.

## Build and Preparation Guidance

Keep all commit-specific work in the case-owned `prepare_script`. It must be
complete and may build the repository, but `test.sh` and `regression.sh` must
remain self-contained and must not perform repository preparation.

The primary build is GNU Make; CMake is an alternative after August 2021.
Useful headless host patterns are:

```bash
make -j8 USE_FB=0 USE_GUI=0 USE_NET=0
make -j8 BUILDDIR=build USE_FB=0 USE_GUI=0 USE_NET=0
cmake -S . -B build -DUSE_GUI=OFF -DRVVM_USE_FB=OFF
cmake --build build -j8
```

Do not assume one output name. The earliest Makefile ignores `BUILDDIR` and
usually writes `release.linux.x86_64/rvvm_x86_64`; later Makefiles commonly
write `build/rvvm_x86_64`. The post-2025 layout also builds shared library
artifacts by default. Discover and verify the executable produced by the
selected commit rather than hard-coding a layout from another epoch.

Use only options present or harmless for the selected commit. Historical
CMake options use `RVVM_USE_*`; recent CMake uses `USE_*`. Before the 2025
Make overhaul, the GUI switch is normally `USE_FB`; afterward, use
`USE_GUI`, `USE_X11`, `USE_WAYLAND`, and `USE_SDL` as appropriate. Network,
JNI, and GDB-stub defaults also changed. Disable unrelated GUI/network
features for focused core or device tests, but enable the affected backend
when its behavior is the target.

RVVM has no uniformly self-contained test suite across this history. Some
historical `make test` targets expect a separately supplied RISC-V test
archive. Do not make that unavailable archive a case dependency. Prefer a
small behavioral harness or a minimal cross-compiled RISC-V payload that
directly exercises the repaired behavior.

## Focused Dynamic Verification

Good routes include:

- Compile a temporary C harness against the selected public API and the
  smallest needed RVVM sources, then execute it and assert observable device,
  protocol, emulator, or backend behavior.
- For internal device helpers with no public entry point, a temporary
  translation unit may include the relevant implementation file and provide
  narrowly scoped dependency stubs. Use `-ffunction-sections
  -fdata-sections -Wl,--gc-sections` when this keeps unrelated emulator code
  out of the harness. The test must call the behavior dynamically; compiling
  or reading source text alone is not a valid signal.
- For CPU, MMU, JIT, or instruction changes, cross-compile a minimal RISC-V
  payload with `riscv64-linux-gnu-gcc` or
  `riscv64-unknown-elf-gcc`, run it through the built RVVM path, and check its
  runtime output or architectural result.
- For networking, HID, UART, storage, sound, X11, or Wayland changes, use a
  deterministic in-process fake backend or synthetic packet/report/register
  sequence when real host hardware or a display server is unnecessary.
- Sanitizers and Valgrind can strengthen a focused runtime assertion, but a
  sanitizer-only compilation failure is not the intended fail-to-pass signal.

Both persisted scripts must create temporary sources, payloads, fixtures, and
outputs themselves (for example with `mktemp -d` plus a cleanup trap). Do not
persist auxiliary testbench files in the artifact directory. Do not use
`git diff`, `git status`, repository source text, or patch contents to decide
PASS/FAIL. Emit exact target markers from the dynamic run where practical.

The regression must exercise a related invariant rather than repeat the
target assertion. Examples of suitable relationships are: an unaffected
command beside a changed command, an absolute-input path beside a relative
path, a full transfer beside a short-transfer recovery path, or a neighboring
instruction/device-register behavior.

## Historical Traps

- Header roots differ: older trees primarily use `-Isrc -Isrc/devices`, while
  recent trees may also require `-Iinclude` for `<rvvm/...>` public headers.
- Default LTO can obscure small harness link failures. A focused harness may
  disable LTO or compile only required sections without weakening its runtime
  assertion.
- The base image has full Git history, but the prepared-image renderer checks
  out `base_sha` and replaces the original history with a source snapshot
  before running `prepare_script`. Do not make case preparation depend on
  original tags or commit ancestry; use the supplied `base_sha`, selected
  profile, and checked-out files as the preparation inputs.
- A missing display, audio device, TAP permission, or raw-socket capability is
  not an intended behavioral failure. Prefer deterministic fakes unless the
  sourced change specifically requires a real service and the service is
  reliable in fresh local containers.
- Clean or isolate output directories during preparation so stale objects do
  not hide source changes between the base and gold executions.

## Required Validation

Render a case-owned prepared image from `host-gcc11` using the complete
`prepare_script`. Run `base_test`, `base_regression`, `gold_test`, and
`gold_regression` through the supplied local executor. Each stage must use a
fresh local Docker container with host networking, `/workspace/rvvm`, 8 CPUs,
and 64 GiB memory. The required result remains: intended base target failure,
base regression pass, gold target pass, and gold regression pass.

Use the exact status meanings and failure-stage enums from
`skills/repo-template/references/case-validation-contract.md`.
Generation without mechanical acceptance and successful independent reverify
is not accepted.
