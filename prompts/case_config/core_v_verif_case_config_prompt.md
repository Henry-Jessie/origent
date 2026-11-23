# `openhwgroup/core-v-verif` case addendum

Use the single repository profile `sv-oss-riscv` supplied in `Current Case`.
Its repository image is `hwe-core-v-verif-sv-oss-riscv:v1`, with workdir
`/workspace/core-v-verif`.  The template import path is
`harness.repos.assembly.core_v_verif:template`.

## Repository and history

This is a SystemVerilog/UVM verification repository whose case language label is
Assembly because many cases exercise RISC-V assembly/firmware paths.  Candidate
bases span 2020-04 through 2025-05.  The durable epochs are:

* 2020 legacy `cv32/sim/uvmt_cv32/Makefile` and `cv32/sim/Common.mk`;
* 2021 onward per-core `cv32e40p`, `cv32e40s`, and `cv32e40x` trees with
  `sim/uvmt/Makefile`, `ExternalRepos.mk`, and shared `mk/uvmt/uvmt.mk`;
* 2022 onward Python/YAML utilities (`bin/requirements.txt`), and 2023 onward
  optional vendored Spike sources under `vendor/riscv/riscv-isa-sim`.

The prepared image supplies GCC/G++, Clang, Make, Autotools, CMake/Ninja,
Verilator 5, Icarus Verilog, Yosys, Z3, Boolector, Python 3 with YAML/Jinja2/
Pexpect/Pandas/bitstring/tabulate, and the Ubuntu RISC-V cross compiler
(`riscv64-unknown-elf-*` plus `riscv32-unknown-elf-*` aliases).  It does not
provide commercial VCS, Questa, Xcelium, Riviera, Imperas, or OVP licenses.
The profile exports the opt-in compatibility value
`HWE_HISTORICAL_SPIKE_CXXFLAGS=-include cstdint`.  When a case builds a pinned
pre-2023 Spike/FESVR revision that lacks its own fixed-width integer include,
pass that value only to its configure/build step, for example
`CXXFLAGS="$HWE_HISTORICAL_SPIKE_CXXFLAGS" ./configure ...`.  Do not export it
as process-wide `CXXFLAGS`: that leaks into Verilator-generated PCH builds.
`VERILATOR_INSTALL_DIR=/usr` is also exported for vendored Spike/FESVR makefiles
that locate `svdpi.h` beneath `$VERILATOR_INSTALL_DIR/share/verilator`.

## Preparation and focused verification

`prepare_script.sh` owns all case-specific work after the executor checks out
`base_sha`: initialize only the `vendor/riscv/riscv-isa-sim/yaml-cpp` submodule
when the selected base contains that gitlink and the focused test actually needs
it; install or configure any historical Python/vendor dependency using the
already available tools; and create generated firmware/assembly artifacts needed
by both scripts.  Do not read or apply `gold.patch`, switch commits, or decide
whether the behavior passes in preparation.

Prefer a small open-source dynamic test over a full UVM regression.  Prefer
`verilator --binary/--timing` for repository SystemVerilog, especially 2020-2023
sources: Icarus 12 rejects the repository's common automatic block-local
declarations with an unsupported variable-lifetime error before simulation.
Use `iverilog -g2012` plus `vvp` only after source inspection establishes that
the focused compilation closure avoids those constructs; an Icarus frontend
error is never the intended target failure.  `verilator --lint-only` is also
useful when lint is itself a proportional dynamic compile route.  For assembly
or firmware changes, compile with `riscv64-unknown-elf-gcc` (or the aliased
`riscv32-unknown-elf-gcc`) and exercise the resulting object/ELF through a
self-contained simulator harness when the patch makes that feasible.  Yosys
and the SMT tools are available for focused combinational/formal checks.

Historical paths are not interchangeable: inspect the selected base before
choosing `cv32`, `cv32e40p`, `cv32e40s`, or `cv32e40x`; do not assume the modern
`mk/uvmt` tree exists in 2020 bases.  The normal simulator make targets are
under each core's `sim/uvmt`; `CV_CORE`, `CV_SIMULATOR`, `SIMULATOR`, `CFG`,
`TEST`, `RUN_INDEX`, and `CV_SW_*` variables select the flow.  Proprietary
simulator targets are documentation/context only unless the focused behavior can
be reproduced with an installed open-source tool.

`test.sh` and `regression.sh` must create all temporary benches, stimuli, and
configuration internally and leave no auxiliary test files in the artifact
directory.  `test.sh` must fail on the unpatched base with an exact dynamic
failure signature and pass after the patch with an exact dynamic pass signature.
`regression.sh` must exercise a distinct, meaningful related invariant and pass
on both states.  Do not use source inspection, `git diff/status`, patch files,
or generated symbol names as the behavioral signal.

## Validation contract

Follow `skills/repo-template/references/case-validation-contract.md`
for artifact ownership, script restrictions, result fields/statuses, and the
required matrix:

| stage | state | expected |
| --- | --- | --- |
| `base_test` | base only | fail with intended signature |
| `base_regression` | base only | pass |
| `gold_test` | base plus `gold.patch` | pass with intended signature |
| `gold_regression` | base plus `gold.patch` | pass |

Use the supplied local executor exactly once for the case.  It builds a
case-owned prepared image from the selected profile and runs each stage in a
fresh local Docker container with host networking, the template workdir,
`8 CPU`, `64GiB`, and a 2,048-PID limit.  Preparation has its own build timeout;
each test script must complete within the contract's 1,200-second allowance.
Record `status` and failure stages according to the contract; a compilation or
missing-tool error is `error`, not a successful base failure.  Write all required
fields to `result.json`, including non-empty target signatures and log paths.
