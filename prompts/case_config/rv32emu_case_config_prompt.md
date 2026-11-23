# rv32emu Case-Configuration Addendum

This addendum applies only to `sysprog21/rv32emu`. The common Case prompt and
`case-validation-contract.md` remain authoritative for artifact ownership,
script rules, result fields, status definitions, the four-stage matrix, and
acceptance.

## Repository profile

Use the existing profile `gcc11-llvm17-18-riscv15` for every selected rv32emu
candidate. Its repository image is
`hwe-rv32emu-gcc11-llvm17-18-rv15:v1`, its base is Ubuntu 22.04, and its
workdir is `/workspace/rv32emu`.

The candidate history runs from January 2022 through May 2026. Although the
source layout, optional features, and configuration interface changed, the
host ABI did not require separate profiles. This profile deliberately carries
GCC 11, Clang/LLVM 17 and 18, SDL2/SDL2_mixer, `dtc`, Python, and xPack
RISC-V GCC 15.2. LLVM 17 supports early T2C Makefiles that name
`llvm-config-17`; LLVM 18 supports the later pin and remains accepted by the
recent LLVM 18--21 detection logic. The repository image also fetches public
PR heads so historical base objects missing from the ordinary branch graph are
checkoutable.

Do not invent a narrower or newer profile in a case. A missing durable host
tool, checkout failure, or profile-wide compiler incompatibility is
`repo_template_needs_update`; a case-specific preparation or behavioral
problem is not.

## Build and dependency epochs

- Early 2022 candidates keep C sources at the repository root and use a
  direct GNU Make build. `make` produces `build/rv32emu`; `make check` runs
  checked-in RISC-V ELF programs. The earliest Makefiles hard-enable SDL, so
  passing `ENABLE_SDL=0` may not disable it, but the profile contains SDL2.
- From September 2022 onward sources live under `src/`. Make feature variables
  such as `ENABLE_EXT_F`, `ENABLE_SDL`, `ENABLE_JIT`, and later `ENABLE_T2C`
  control builds. Use `make distclean` before changing configurations when the
  target exists.
- SoftFloat became a `src/softfloat` submodule in late 2023. Later trees add
  `src/mini-gdbstub`, `src/ieeelib`, `src/dtc`, architecture-test, benchmark,
  and game submodules. Initialize only the submodule paths the chosen dynamic
  route needs. Do this in `prepare_script`, while the original checkout Git
  metadata still exists.
- T2C appears in the 2024-era Makefiles and initially probes
  `llvm-config-17`. Later candidates use `.ci/llvm-version` 18 and then accept
  LLVM 18--21. Prefer the Makefile's native detection; when a candidate
  accepts an override, `LLVM_CONFIG=llvm-config-18` is an explicit choice.
  Verify that T2C was actually compiled (normally `build/t2c.o`) before using
  it as test evidence.
- Late December 2025 candidates add `configs/`; January 2026 candidates
  integrate Kconfig through `mk/kconfig.mk`. When that integration is present,
  run the appropriate `make defconfig`, `make jit_defconfig`,
  `make system_defconfig`, or `make system_jit_defconfig` before building.
  Do not assume that the mere presence of `configs/` means the full Kconfig
  interface is already active.

`prepare_script` must contain all commit-specific dependency initialization,
configuration, generated-source setup, and compilation needed by both test
scripts. It must not apply the gold patch or change commits. Build outputs and
generated configuration may be retained in the prepared baseline, but the
two test scripts must remain self-contained and must not depend on a persisted
case-specific auxiliary test file.

## Useful dynamic verification routes

Choose the smallest route that directly observes the repaired behavior:

- For instruction semantics, create a temporary bare-metal RISC-V assembly or
  C program inside the test script, compile it with
  `riscv32-unknown-elf-gcc` (or `riscv-none-elf-gcc`), execute it with the
  prepared `build/rv32emu`, and assert its observable output and exit status.
  Keep linker/startup code inside the script when custom code requires it.
- Account for historical exit signaling. Early executables may return host
  status zero while printing `inferior exit code N`; later executables may
  propagate the guest status directly. Determine the selected commit's actual
  behavior dynamically and validate the semantic guest result without assuming
  one repository-wide host-status convention.
- `make check` exercises the emulator with the repository's sample ELF
  programs. Where available, individual `check-*` targets are preferable to
  the full group. Confirm the target exists at the selected base before using
  it.
- Middle and recent histories provide focused host unit targets such as
  `tests`, `run-test-cache`, `run-test-map`, and `run-test-path`. A temporary
  host harness compiled against the affected module is also credible when it
  executes the repaired API or invariant rather than inspecting source text.
  Reuse the selected Makefile's compile definitions when a public module header
  depends on generated configuration; obtain the focused object build flags
  from the Make target rather than inventing feature macros.
- JIT cases should use a program that reliably crosses the candidate's JIT
  threshold and should confirm the intended runtime path. Compare interpreter
  and JIT output only when that comparison targets the repaired behavior.
- T2C and system-emulation cases may require `jit_defconfig`,
  `system_defconfig`, or `system_jit_defconfig`. The Linux boot scripts and
  architecture compliance flow download or build substantial artifacts; use
  them only when a focused emulator or unit route cannot expose the bug.
- `misalign`, `misalign-in-blk-emu`, `mmu-test`, `gdbstub-test`, and
  `arch-test` exist only in portions of the history. Inspect the selected
  commit before relying on them.

The regression script should cover a nearby invariant using a distinct input
or target—for example, a related instruction family, interpreter execution
when the target is JIT-specific, or a focused unit target adjacent to the
affected module. It must be meaningful, pass on base and gold, and not be a
renamed duplicate of `test.sh`.

## Historical traps

- Candidate base commits are not all ancestors of the current default branch.
  The profile supplies the objects; do not fetch a PR head as a substitute for
  the supplied patch and do not change the normalized host clone checkout.
- Make may initialize submodules automatically. After the prepared snapshot
  replaces repository Git metadata those updates are no longer possible, so
  every required submodule must be initialized during `prepare_script`.
- Generated files include configurations, JIT templates, artifacts, and
  compiled guest programs. Generate them during preparation, not in a way
  that causes base and gold stages to use different setup.
- The prepared image contains base-built objects. Each behavioral script must
  invoke the smallest necessary build or object target before execution so that
  both the base tree and the freshly gold-patched tree compile their current
  sources. Do not let a stale prepared binary hide or fabricate the patch
  effect.
- Headless execution is preferred. Disable SDL where the selected Makefile
  supports it; never require an interactive display for the validation
  signal.
- A compiler error, unavailable downloaded artifact, timeout, sanitizer-only
  crash unrelated to the PR, or missing submodule is an error, not the
  intended base failure. Do not convert infrastructure errors into a
  fail-to-pass signal.
- Do not decide outcomes from source text, the patch, Git status/diff, or an
  exact implementation detail. Parse emulator output, test output, exit
  status, or another result of actual execution.

## Local execution requirements

Render a case-owned prepared image using the complete case-owned
`prepare_script`; never retag or overwrite the repository-level image. Verify
the rendered metadata identifies profile `gcc11-llvm17-18-riscv15`, workdir
`/workspace/rv32emu`, and the case-owned image name.

Run the contract's four stages through the supplied local executor. Each stage
must run in a fresh local Docker container with host networking, 8 CPU, 64 GiB
memory, the template workdir, and identical `test.sh` or `regression.sh`
bytes. The required matrix is base test fail with the intended signal, base
regression pass, gold test pass, and gold regression pass. Use the status
definitions from `case-validation-contract.md` exactly and claim `success`
only when the executor reports mechanical acceptance.

After copying the executor evidence into `result.json`, remove its transient
case-directory `prepared_head.txt`. The prepared baseline SHA remains in
`logs/local_execution.json`; retaining the transient file violates the
three-script artifact contract and mechanical acceptance.
