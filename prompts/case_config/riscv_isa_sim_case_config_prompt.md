# riscv-software-src/riscv-isa-sim Case Guidance

Use the authoritative status definitions, artifact ownership rules, result schema,
and acceptance policy in
`skills/repo-template/references/case-validation-contract.md`. This
addendum only documents repository-specific environment and verification guidance.

## Repository Profile

Use the explicit profile `gcc12-autotools-rv15` for every admitted candidate in
this repository. Its repository-level image is
`hwe-riscv-isa-sim-gcc12-rv15:v1`, its base OS is Ubuntu 22.04, and its workdir is
`/workspace/riscv-isa-sim`.

The profile was checked against all 212 distinct candidate base commits spanning
2017-04 through 2026-05. Fifteen bases use the historical external-FESVR layout;
197 include FESVR in-tree. A pinned compatibility prefix at
`/opt/riscv-legacy` covers the former, while the same GCC 12 host toolchain,
Autotools/Make tools, device-tree compiler, Boost libraries, and RISC-V GCC 15.2
cross-toolchain cover both layouts. Two otherwise-unreachable 2021 candidate bases
are retained under `refs/hwe/candidate-bases/` in the image clone.

Do not invent another profile for a case. Treat a reproducible missing durable
dependency or unreachable selected commit as `repo_template_needs_update` under
the contract.

## Complete Case Preparation

Every worker must supply a complete case-owned `prepare_script`. Use the checked-in
`configure` script and an out-of-tree build directory such as `build-hwe`. A robust
starting pattern is:

```bash
#!/usr/bin/env bash
set -euo pipefail
rm -rf build-hwe
mkdir build-hwe
cd build-hwe
configure_args=(--prefix=/opt/riscv)
cxx=g++-12
if [[ ! -f ../fesvr/fesvr.ac ]]; then
  configure_args+=(--with-fesvr=/opt/riscv-legacy)
  cxx="g++-12 -include stdexcept"
fi
../configure "${configure_args[@]}" CC=gcc-12 CXX="$cxx"
make -j8
test -x ./spike
test -x ./spike-dasm
```

The historical layout check is dependency selection, not a pass/fail oracle. Do
not check out or reset commits, read/apply `gold.patch`, or put preparation in
either persisted test script. Do not run `autoconf` unless the selected base
actually lacks a usable generated `configure`; generated build files vary across
history. Preserve the C++ standard chosen by the selected commit unless an observed
compiler error proves an override is necessary.

## Useful Dynamic Verification Routes

The main build products are normally under `build-hwe/`:

- `spike` runs target ELF programs and exposes simulator/CSR/MMU/device behavior.
- `spike-dasm` accepts instruction words on stdin and is a focused route for
  instruction-decoding and operand-format behavior.
- `libsoftfloat.a`, `libriscv.a`, `libdisasm.a`, and `libfesvr.a` can support small
  temporary host-side harnesses when their public headers and link dependencies
  are used.
- The RISC-V compiler is available as `riscv-none-elf-*` and through
  `riscv64-unknown-elf-*` / `riscv32-unknown-elf-*` aliases. Small bare-metal ELF
  stimuli should use an internal linker script/startup and a bounded, observable
  exit protocol rather than depending on an unavailable proxy kernel.
- Some newer bases include `ci-tests/`; use only a focused relevant route. The
  repository-wide `make check` is not a substitute for the target test and can
  depend on historical external test assets.

Historical builds create shared libraries next to the executables but use the
installation prefix as their rpath. Invoke an uninstalled build product with
`LD_LIBRARY_PATH="$PWD/build-hwe${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"` (or the
equivalent absolute build path) so a missing `libriscv.so` is not mistaken for a
behavioral signal.

Each `test.sh` and `regression.sh` must create any C/C++ harness, assembly program,
linker script, instruction stream, or expected-output file in its own temporary
directory. Rebuild the affected target with `make -C build-hwe -j8` after patch
application when necessary. Parse only output from a real compile, disassembly,
simulation, or executable harness; never use source inspection or Git state as the
result signal.

Good focused patterns include:

- feed exact encoded words to `build-hwe/spike-dasm` and assert emitted dynamic
  disassembly for decoder/formatting changes;
- compile and run a temporary host harness against the built SoftFloat or simulator
  libraries for library-level arithmetic/state behavior;
- compile a minimal RISC-V ELF and run it with bounded Spike options for instruction,
  CSR, trap, MMU, reset-vector, and device behavior;
- exercise a narrow CLI or FESVR behavior with controlled stdin, stdout, terminal,
  signal, and timeout handling when the patch changes those interfaces.

The regression must cover a related invariant that is meaningful on both source
states; it must not duplicate the target assertion or merely report tool versions.

## Historical Traps

- Bases before `f49618ca9d674ec7e596118f85027c4b503862ac` require
  `--with-fesvr=/opt/riscv-legacy`; later bases bundle FESVR and should not use the
  external option. Those early sources also depend on a transitive
  `<stdexcept>` include, so retain the shown `CXX="g++-12 -include stdexcept"`
  compatibility setting.
- Executable and library names are generated in the out-of-tree build directory,
  not the source root. Header and library composition changes across the history.
- ISA names, accepted extension strings, generated encoding headers, and RISC-V
  assembler mnemonics evolve independently. Raw instruction encodings can be more
  stable for a narrowly targeted simulator test, provided execution remains real.
- A nonzero configure, compiler, linker, simulator, or timeout outcome is an
  `error` unless the exact intended behavioral signature is observed.
- Avoid unbounded interactive/debug sessions and background-process tests. Give
  every process a deterministic input and bounded completion path.

## Required Four-Stage Validation

Use the same exact `test.sh` bytes for `base_test` and `gold_test`, and the same
exact `regression.sh` bytes for `base_regression` and `gold_regression`. The local
executor must build the case-owned prepared image, preserve workdir
`/workspace/riscv-isa-sim`, and run each stage in its own local Docker container
with host networking, 8 CPUs, and 64 GiB memory.

The required matrix remains: intended target failure on base, meaningful regression
pass on base, target pass with `gold.patch`, and regression pass with `gold.patch`.
Use exact non-empty target signatures and copy all outcomes and log paths from the
local executor into `result.json`. Generation without mechanical acceptance and
independent local-Docker reverify is not accepted.
