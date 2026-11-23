# OpenSBI Case-Configuration Addendum

This addendum supplements `common_case_config_prompt.md` for
`riscv-software-src/opensbi`. The HWE case-validation contract remains
authoritative, including its status definitions in
`skills/repo-template/references/case-validation-contract.md`.

## Repository profile

Use the existing template import and profile exactly as follows:

```text
template: harness.repos.c.opensbi:template
profile: riscv-gcc10-qemu6
repository image: hwe-opensbi-riscv-gcc10-qemu6:v1
workdir: /workspace/opensbi
```

All admitted OpenSBI candidates use this profile. The 20 unique candidate
bases span December 2018 through May 2019. They use one compatible RISC-V
bare-metal GCC/QEMU environment, have no gitlinks or submodules, and carry no
pinned dependency manifest. Source and Makefile layouts change within the
window, but that does not require another toolchain profile.

The profile supplies Make, native GCC, RISC-V GCC/binutils, RV32 and RV64 QEMU,
DTC, GDB, Python, and common shell tools. `CROSS_COMPILE` is already
`riscv64-unknown-elf-`. Keep the profile's compiler wrapper on `PATH`: it adds
the freestanding behavior and narrow historical warning compatibility needed
by these pre-2020 sources. Do not replace it with `/usr/bin/...` unless the
observed case requires and validates that change.

## Historical build layouts

Detect the checked-out tree instead of assuming the current upstream layout:

- Early bases use `PLAT=qemu/virt`, sources under `plat/`, and firmware under
  `build/plat/qemu/virt/blob/`.
- Later bases use `PLATFORM=qemu/virt`, sources under `platform/`, and firmware
  under `build/platform/qemu/virt/firmware/`.
- Later 2019 bases may support `FW_DYNAMIC`; earlier ones legitimately do not.
- There is no repository-native unit-test suite in this candidate window. A
  bare `make` or successful archive build is not enough to validate a behavior.

Useful repository-level build patterns are:

```bash
# Early layout
make -j8 PLAT=qemu/virt

# Later layout
make -j8 PLATFORM=qemu/virt

# Keep configuration changes from reusing stale objects
make distclean
```

When a case genuinely targets RV32 on the early `PLATFORM` layout, the packaged
multilib toolchain may need explicit compatible ABI and linker selection. An
observed working pattern is:

```bash
make -j8 PLATFORM=qemu/virt OPENSBI_CC_XLEN=32 \
  platform-cflags-y='-mabi=ilp32d -march=rv32imafdc -mcmodel=medany' \
  platform-asflags-y='-mabi=ilp32d -march=rv32imafdc -mcmodel=medany' \
  LD='riscv64-unknown-elf-ld -m elf32lriscv' \
  LDFLAGS='-g -Wall -nostdlib -Wl,--build-id=none -N -static-libgcc -lgcc -march=rv32imafdc -mabi=ilp32d'
```

Use that only when it matches the selected base and target behavior. Always
start RV32/RV64 or firmware-option changes from a clean build tree.

## QEMU and dynamic verification

Ubuntu's QEMU supplies its own default OpenSBI BIOS. Historical OpenSBI
firmware loaded as the kernel overlaps it unless QEMU is given `-bios none`.
Use commands shaped like:

```bash
timeout <seconds> qemu-system-riscv64 \
  -M virt -m 256M -nographic -bios none -kernel <firmware.elf>

timeout <seconds> qemu-system-riscv32 \
  -M virt -m 256M -nographic -bios none -kernel <firmware.elf>
```

Many bundled payloads deliberately wait forever, so timeout exit 124 is not by
itself a pass or fail signal. Require the intended console marker, QEMU exit
behavior, or another exact dynamic observation. A normal boot commonly emits
an OpenSBI banner, platform information, and, on later bases, `Test payload
running`.

Strong focused routes include:

- Generate a minimal temporary RISC-V payload inside `test.sh`, compile and
  objcopy it, embed it with `FW_PAYLOAD_PATH`, boot the resulting firmware, and
  assert the relevant SBI/QEMU behavior.
- Compile the affected firmware or library path under the appropriate XLEN and
  inspect generated ELF properties or runtime output, when those properties
  are the repaired behavior rather than a proxy for source text.
- Build a temporary executable harness around a callable C component, using
  controlled stubs and runtime assertions. The harness must execute the real
  repository implementation.
- For firmware-type support, invoke the real Make flow and validate the
  resulting ELF/bin artifact. Pair it with a meaningful related firmware boot
  or build regression.

Do not pass merely because a symbol or source line exists. Do not inspect
repository source text, diffs, or `gold.patch` from `test.sh` or
`regression.sh`. Temporary assembly, C, linker scripts, payloads, logs, and
build directories must be created by the script and removed with a trap or
kept under a script-owned temporary directory.

## Preparation and regressions

The case-owned `prepare_script` runs after checkout. It must be complete for the
selected base, but should normally rely on the toolchains already in the
profile. Put any case-specific configuration or generated setup there; do not
apply a patch, change commits, or decide test outcomes in preparation.

Both persisted scripts must start with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

`test.sh` should isolate one repaired behavior and emit exact parseable
failure/pass markers. `regression.sh` should exercise a nearby invariant such
as the other XLEN, another firmware type, or a normal QEMU payload boot. It must
pass on base and gold, remain distinct from the target test, and clean before a
different Make configuration.

Run the supplied local executor exactly once after authoring the artifacts. It
owns baseline restoration, patch application, prepared-image construction, and
the four fresh containers. The case-owned prepared image and every stage must
use local Docker, host networking, `/workspace/opensbi`, 8 CPUs, and 64 GiB.
Only report `success` when the executor records the required matrix and
`accepted` is true; otherwise use the exact status and failure semantics from
the case-validation contract.
