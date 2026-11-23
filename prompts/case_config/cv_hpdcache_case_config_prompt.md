# openhwgroup/cv-hpdcache Case Guidance

Use the authoritative status definitions and artifact rules in
`skills/repo-template/references/case-validation-contract.md`.
This addendum only describes repository-specific environment and verification
choices.

## Repository profile

Select the explicit profile `gcc13-verilator5028-systemc301` for every admitted
candidate in this repository. The repository-level image is
`hwe-cv-hpdcache-gcc13-vlt5028:v1`, and its workdir is
`/workspace/cv-hpdcache`.

The selected candidate bases cover December 2023 through April 2026. One profile
is sufficient: early bases contain only SystemVerilog RTL and file lists, while
the testbench-bearing bases consistently pin Verilator 5.028, SystemC 3.0.1, and
SCV 2.0.1. The image also provides GCC/G++ 13, Icarus Verilog, Make, Perl, and a
Python virtual environment with HJSON and Mako. No selected base has a git
submodule.

## Build and verification routes

The principal repository flow is a SystemVerilog DUT verilated into a C++/SystemC
testbench. On bases that contain `rtl/tb/Makefile`, useful focused forms include:

```bash
make -C rtl/tb verilate DISABLE_TRACE=1 CONFIG=<config-path>
make -C rtl/tb build DISABLE_TRACE=1 CONFIG=<config-path> -j8
make -C rtl/tb run DISABLE_TRACE=1 CONFIG=<config-path> \
  SEQUENCE=<focused-sequence> NTRANSACTIONS=<small-bounded-count> \
  TIMEOUT=<bounded-cycle-count> SEED=<fixed-seed> LOG_LEVEL=1
```

The Makefile's DUT is `hpdcache_wrapper`, not `hpdcache`. A successful Verilator
generation therefore creates `Vhpdcache_wrapper.mk`, and a completed build creates
`Vhpdcache_wrapper`, under the selected `BUILD_DIR`. If a preparation script checks
generated artifacts, use those exact names or derive them from the selected base's
`DUT` variable; do not guess the artifact name from the repository name.

Use `rtl/tb/default_config.mk`, `embedded_config.mk`, or `hpc_config.mk` on the
older testbench layout. Use the corresponding files under `rtl/tb/configs/` on
later bases. Confirm the path at the selected base instead of assuming the
relocation date. The testbench scan scripts and simulator exit status are useful
signals; parse only outputs created by the dynamic run.

For a focused RTL bug, a self-contained script may create a temporary
SystemVerilog harness and compile/run it with Verilator (preferred for the full
language surface) or Icarus when the isolated module is supported. Expand
`rtl/hpdcache.Flist` with `HPDCACHE_DIR=/workspace/cv-hpdcache` when a complete
design file list is needed. Keep temporary harnesses outside the persisted Case
artifact pair and remove them with a shell trap.

Meaningful regressions can use a distinct bounded sequence, configuration, seed,
or a separate invariant in the same unit. They must exercise related dynamic
behavior and must not duplicate the target check. Keep transaction counts small
once the required four-stage matrix is demonstrated.

## Historical and dependency traps

- Bases before the October 2024 testbench introduction have no `rtl/tb/Makefile`
  or repository CI installer scripts. Use a case-owned temporary unit harness or
  a focused Verilator compile/simulation; do not attempt to prepare files from a
  later commit. A monolithic early full-top lint is not a reliable route: the
  historical integration expects externally selected SRAM macros and parameter
  packages, and Verilator 5.028 cannot elaborate one old parameter-typed struct
  member assignment. Focus on the changed unit and its real dependencies.
- `Bender.yml` is absent on the oldest bases and is not required by the checked-in
  Make/file-list flow. Do not make Bender a mandatory preparation step.
- Testbench configuration files moved from `rtl/tb/*.mk` to
  `rtl/tb/configs/*.mk` in May 2025. Several testbench headers were reorganized
  under `rtl/tb/include/` in July 2025.
- Some historical Makefiles do not make `run` depend on `build`. Invoke
  `make ... build` explicitly before `make ... run` in both persisted scripts.
- Late-2025 bases add the vendored OpenTitan SECDED generator plus
  `py-requirements.txt`. Only cases that actually need regenerated vendor output
  should install the selected base's Python requirements and run its documented
  vendor command in `prepare_script`.
- Build products under `rtl/tb/build`, logs, coverage, generated sources, Python
  packages, and any other commit-specific setup belong in the complete
  case-owned `prepare_script`. Do not perform preparation in `test.sh` or
  `regression.sh`.
- Avoid broad random nonregressions. Fix seeds, bound transactions and simulation
  cycles, and use the smallest configuration that exposes the behavior.

## Case artifacts and result matrix

Supply a complete `prepare_script` even when it only verifies the selected
base's paths and prepares a focused build directory. It must not inspect or apply
the gold patch, change commits, or decide pass/fail. Both persisted scripts must
start with `#!/usr/bin/env bash` and `set -euo pipefail`, create all stimuli or
testbench sources internally, and use dynamic execution plus exit status as the
primary signal. They must not read repository source text or Git state to decide
the outcome.

Render a case-owned prepared image from the selected profile and run every stage
through the supplied local executor. Each stage must use a fresh host-networked
container with 8 CPUs, 64 GiB, and `/workspace/cv-hpdcache` as workdir. Required
outcomes are base target fail, base regression pass, gold target pass, and gold
regression pass. Use the contract's exact `success`, `task_quality_issue`,
`uncreatable`, or `repo_template_needs_update` meaning; generation without
mechanical acceptance and independent local-Docker reverify is not accepted.
