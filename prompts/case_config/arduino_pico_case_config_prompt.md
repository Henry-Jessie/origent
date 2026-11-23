# earlephilhower/arduino-pico Case Configuration

This addendum is repository-specific guidance for the common HWE Case worker. The
status definitions, artifact ownership, result schema, script restrictions, and
acceptance policy remain authoritative in
`skills/repo-template/references/case-validation-contract.md`.

## Repository Profile

Use the explicit profile `pqt-linux-x86_64` and template import
`harness.repos.c.arduino_pico:template`.

- Repository image: `hwe-arduino-pico-pqt-linux:v1`
- Workdir: `/workspace/arduino-pico`
- Base OS: Ubuntu 22.04
- Host tools: GCC/G++, Clang, Make, CMake, Ninja, Python 3, Arduino IDE 1.8.19,
  Arduino CLI 1.3.1, AStyle, Codespell, and ARM/RISC-V cross compilers
- Prepared-container resources: host network, 8 CPU, 64 GiB memory

The selected candidates span March 2021 through March 2026. Their checked-in
`package/package_pico_index.template.json` manifests move through pqt tool bundles
from 1.0.1 to 4.1.0, while preserving the same Linux `tools/get.py` interface.
Later manifests add RP2350 ARM and RISC-V targets. This evidence supports one
dynamic profile: the prepared case downloads the exact target tools pinned by its
base commit instead of choosing a profile by date.

Two selected bases (`64adae9bfad8b8962a0533863741ed4f7fe34979` and
`6775f9898affd2959a0c0f2c77da709e4edac999`) are valid upstream commits no longer
reachable from an advertised ref. The repository image fetches those exact objects
in addition to its full clone so every admitted candidate can be checked out.

## Build and Verification Layout

This is an Arduino C/C++ core, not a conventional top-level CMake project.
Important repository entry points include:

- `platform.txt`, `boards.txt`, and
  `package/package_pico_index.template.json` for Arduino platform recipes and
  exact pqt tool versions;
- `tools/get.py` for checksum-verified Linux tool downloads into `system/`;
- `tools/build.py` and `tests/common.sh` / `tests/build.sh` on commits that have
  the historical CI harness;
- `tools/libpico/CMakeLists.txt`, `ota/CMakeLists.txt`, and generated PIO helpers
  for repository-maintenance changes;
- library examples under `libraries/*/examples` for focused sketch compilation.

The candidate checkout retains its original Git history while the case-owned
`prepare_script` runs. Initialize only the submodules needed by the selected target,
using the base commit's names and paths. After preparation, the template flattens
those populated submodules into the self-contained prepared snapshot used by the
four validation containers. Do not initialize every recursive submodule by default.

For a real Arduino sketch build, preparation normally needs:

```bash
mkdir -p /opt/arduino/hardware/pico
ln -sfn /workspace/arduino-pico /opt/arduino/hardware/pico/rp2040
git submodule update --init --jobs 8 ArduinoCore-API pico-sdk
git -C pico-sdk submodule update --init --jobs 8 \
  lib/lwip lib/tinyusb lib/cyw43-driver
if git -C pico-sdk ls-tree HEAD lib/btstack | grep -q '^160000 '; then
  git -C pico-sdk submodule update --init --jobs 8 lib/btstack
fi
(cd /workspace/arduino-pico/tools && python3 get.py)
```

Then compile a focused, case-relevant sketch with `/opt/arduino/arduino-builder`
and the hardware root `/opt/arduino/hardware`. Use `pico:rp2040:rpipico` for the
common RP2040 path; use a board/FQBN actually present in the selected commit for
RP2350, Wi-Fi, Bluetooth, or RISC-V behavior. `tools/build.py` is convenient only
when it exists and its historical fixed FQBN matches the case.

Many changes are more efficiently verified by a small host executable. A test may
generate temporary Arduino/Pico/BTstack/lwIP stub headers and a temporary C++
harness, compile the affected implementation with `g++`, and execute assertions on
observable behavior. Keep the stub surface faithful to the public interfaces used
by the target code. Compilation alone is insufficient for the target test: run the
executable and make its behavioral assertion determine the exit status.

Useful focused routes include:

- core, Wire, SPI, Serial, timing, buffers, and audio: host C/C++ harnesses with
  narrow temporary HAL stubs, or a minimal compiled sketch when hardware coupling
  is too broad;
- networking and protocol libraries: host execution with temporary lwIP/client
  doubles that drive the actual parser or state machine;
- USB/Bluetooth: host execution around descriptors, callbacks, parsers, and state
  transitions, or compile an existing example with the commit-appropriate menu
  options;
- PIO changes: regenerate or compile PIO artifacts with the commit-pinned pioasm,
  then execute any separable host-side encoding/state logic;
- board/platform changes: compile a temporary sketch for the affected FQBN and
  verify an observable build artifact property produced by the toolchain. Do not
  use source-text inspection as the pass/fail oracle.

## Historical Traps

- Candidates before the CI scripts appeared still have `tools/get.py`, the package
  manifest, `platform.txt`, `boards.txt`, and the Fade example. Do not assume
  `tests/build.sh` or `tools/build.py` exists.
- `cores/rp2040/api` is a symlink into the ArduinoCore-API submodule in early
  history and a populated directory in later history. Use the materialized path
  from the prepared image; do not recreate it.
- Submodule names and paths change over time, including HID, TinyUSB, FreeRTOS,
  SdFat, BT, and Pico SDK dependencies. Avoid hard-coding a current submodule
  layout in case scripts.
- The repository ships prebuilt Pico SDK libraries and commit-pinned compilers.
  Mixing a random global compiler with repository link recipes can create unrelated
  ABI or flag failures. Prefer `system/arm-none-eabi/bin` and, when present,
  `system/riscv32-unknown-elf/bin` after `tools/get.py`.
- RP2350 and RISC-V recipes are absent from old candidates. Select only boards and
  menu options present at the base commit.
- Physical GPIO, radio, USB-host, timing, and flash behavior is not available in
  local Docker. Isolate software-visible state, protocol, generated-artifact, or
  compile-time behavior. If the requested behavior intrinsically needs hardware,
  classify the case under the contract with evidence rather than substituting a
  static source check.
- Repository style/package scripts can modify tracked files and are not behavioral
  regressions. Use them only when directly relevant and never inspect `git diff` or
  `git status` to decide a persisted test outcome.

## Case-Owned Preparation and Scripts

`prepare_script` must perform every commit-specific download, configuration, code
generation, or support build needed by both scripts. It must be complete and must
not apply `gold.patch`, switch commits, or decide pass/fail. Keep testbench or
stimulus files out of preparation unless they are ordinary build dependencies;
each persisted test script must create its own temporary inputs.

Write exactly `test.sh` and `regression.sh`, both self-contained with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

The target script must dynamically expose the repaired behavior: intended failure
on base and pass on gold. The regression must exercise a small, meaningful related
invariant and pass on both. Do not duplicate the target assertion, parse source or
Git state, rely on an unexecuted compile, or persist auxiliary test files. Prefer
clear `HWE_BENCH_RESULTS_START` / `HWE_BENCH_RESULTS_END` markers and stable target
failure/pass signatures emitted by the dynamic harness.

The local executor owns the case image, baseline restoration, patch application,
and four fresh containers. Confirm the required matrix—base target fail, base
regression pass, gold target pass, gold regression pass—and copy its exact evidence
into `result.json`. A generation-only success is not accepted; independent reverify
must rebuild the prepared image and repeat all four stages under the case contract.

The executor may materialize `<artifact_dir>/prepared_head.txt` while capturing the
prepared snapshot. Its value is already recorded in
`logs/local_execution.json`; after inspecting that evidence, remove only this
case-owned transient file before writing `result.json` so the artifact directory
contains exactly the contract-allowed files.
