# Microwatt Case-Configuration Addendum

## Repository profile

Use the one admitted profile, `ghdl5-vunit-powerpc64`, for every selected Microwatt
base commit. Its repository-level image is
`hwe-microwatt-ghdl5-vunit-powerpc64:v1`, and its workdir is
`/workspace/microwatt`. The selected bases span September 2019 through April
2026, but inspection found one continuous VHDL-2008/Make/GHDL epoch rather than
a durable toolchain incompatibility. The early Makefile compiles VHDL units
incrementally and later revisions use GHDL's compile/elaborate mode; both use
the same native LLVM-backend GHDL capability.

Microwatt is predominantly VHDL even though this dataset and template package
use the `verilog` language label. The image is based on the official
`ghdl/vunit:llvm` image (GHDL 5 development release with LLVM 14) and supplies
Make, host GCC/G++, VUnit, FuseSoC, Icarus Verilog, Verilator, Yosys,
and little- and big-endian PowerPC64 cross compilers/binutils. There are no
submodules at any selected base. Do not initialize unrelated external FPGA
cores or choose board-synthesis flows when a local simulation can expose the
behavior.

## Preparation and verification routes

Write a complete case-owned `prepare_script` beginning with
`#!/usr/bin/env bash` and `set -euo pipefail`. The image renderer has already
checked out the supplied base before it runs the script. Do not check out or
reset another commit, and do not read or apply `gold.patch` from preparation.
Build every durable prerequisite needed by both scripts in preparation. For a
whole-core software test this normally means `make core_tb`; for a focused RTL
unit it may mean one of the historical `*_tb` Make targets or explicit GHDL
analysis/elaboration. Use at most eight parallel jobs, but run early per-file
GHDL Makefiles serially because concurrent `ghdl -a` processes race while
updating `work-obj08.cf`. VUnit (`python run.py` or
`make check_vunit`) exists only in the later history and is not a universal
entry point.

Useful dynamic patterns include:

- Build `core_tb`, place a PowerPC test image as `main_ram.bin` in a temporary
  directory, run `/workspace/microwatt/core_tb`, and validate architectural or
  console output only after proving that the chosen base emits a non-empty
  trace. Existing `scripts/run_test.sh <name>` and
  `scripts/run_test_console.sh <name>` show the historical output conventions.
  Stage A confirmed `scripts/run_test.sh 1` on the September 2019 base, but the
  same numeric architectural-output helper produced an empty/mismatched trace
  on the June 2021 base under the profile's GHDL 5 image. Prefer a focused RTL
  bench on later bases unless case exploration proves the software route.
- Run one existing software regression with `make <test-name>` or one console
  regression with the repository helper. Many selected bases carry prebuilt
  `tests/*.bin` images, while later bases also have per-test Makefiles using
  `powerpc64le-linux-gnu-`.
- For a narrow RTL behavior, have each persisted script create its temporary
  VHDL testbench under `mktemp -d`, analyze repository sources plus that
  testbench with `ghdl -a --std=08`, elaborate it, and run it with
  `--assert-level=error`. Select source order from the base revision during
  case exploration; source lists and unit names change over time.
- Stable small regression candidates include independent unit benches such as
  divider, multiplier, rotator/count-zero/count-bits, cache, PLRU, or reset
  benches when present at the chosen base. Later Makefiles also expose
  `tests_soc` and `check_vunit`, but broad suites are unnecessary.

Keep `test.sh` and `regression.sh` self-contained: each must create and remove
any auxiliary stimulus or testbench it needs. The same two script bytes run on
base and gold states. Use simulator exit status plus a clear parseable marker
as the primary signal. The target script must observe the repaired ISA, RTL,
cache/MMU, interrupt, or debug behavior; compilation alone and source-text or
diff inspection are not behavioral tests. The regression must exercise a
distinct, meaningful nearby invariant and pass in both states.

## Historical traps

- Early 2019 Makefiles use per-file `.o` rules and contain
  `simple_ram_behavioural_tb`; later trees use `ghdl -c` over explicit source
  lists. Do not assume VUnit, `tests/Makefile.test`, `git.vhdl.in`, or every
  modern test target exists.
- Source ordering matters to GHDL. Reuse the checked-out Makefile when
  possible. If a custom bench is necessary, derive a minimal ordered source
  list for that exact base during exploration rather than copying the current
  list.
- Some full-core simulations deliberately terminate with an assertion after
  emitting architectural output, and repository helpers sometimes mask that
  exit while comparing output. A test may account for an expected simulator
  stop only after it proves the intended semantic marker; unrelated analysis,
  elaboration, or runtime failures are errors.
- `scripts/run_test.sh` sorts architectural register output and ignores GPR31;
  console helpers may filter the debug-socket warning. Do not accept an empty
  capture or broaden those filters to hide unrelated failures.
- Software test sources use freestanding little-endian PowerPC64 flags and
  generally expect `CROSS_COMPILE=powerpc64le-linux-gnu-`. Prefer supplied
  binaries when they already exercise the behavior. If compiling new
  stimulus, keep it minimal and confirm the exact base's linker script and
  include layout.
- FPGA board, LiteDRAM, LiteEth, LiteSDCard, nextpnr, and Vivado paths bring
  generated or external cores and are not the default readiness route.
  Verilator is useful only where the selected base has a complete supported
  target; plain GHDL is the broad historical path.

## Required validation

Render a case-owned prepared image from `ghdl5-vunit-powerpc64` using the complete
case preparation script and verify that metadata identifies the profile,
workdir, base commit, case image, and local-Docker runtime. Use only the
supplied local executor. It builds the image and runs `base_test`,
`base_regression`, `gold_test`, and `gold_regression` in four fresh containers,
each with host networking, 8 CPUs, and 64 GiB. A success requires the matrix
target fail, base regression pass, gold target pass, gold regression pass.

The status definitions, failure stages, complete result schema, forbidden
script operations, signature rules, and acceptance policy are authoritative in
`skills/repo-template/references/case-validation-contract.md`.
Do not weaken them or report generation-only evidence as acceptance.
