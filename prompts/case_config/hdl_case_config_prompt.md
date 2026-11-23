# analogdevicesinc/hdl Case-Configuration Addendum

This addendum supplements
`prompts/case_config/common_case_config_prompt.md`. The authoritative artifact
ownership, script rules, result schema, status definitions, and acceptance
policy remain in
`skills/repo-template/references/case-validation-contract.md`.

## Repository profile

Use the existing `iverilog11-make` profile for every case in this repository.
It was selected from 236 candidate rows (214 unique base commits, 2018-2026)
because the portable verification interface remains Make/shell-driven
Verilog/SystemVerilog throughout that history.

- Template: `harness.repos.verilog.hdl:template`
- Repository image: `hwe-hdl-iverilog11:v1`
- Workdir: `/workspace/hdl`
- Base OS: Ubuntu 22.04
- Available tools: Icarus Verilog 11.0 (`iverilog` and `vvp`), Verilator
  4.038, Yosys 0.9, Make 4.3, GCC/G++ 11.4, Tcl 8.6, Python 3.10, jq, and
  standard Unix build utilities
- Candidate commits do not contain gitlinks. Do not initialize submodules.
- Three otherwise-unreachable historical bases are retained by exact SHA in
  the repository image; ordinary candidate commits are present in the full
  clone history.

Do not invent a vendor-tool profile. Vivado and Quartus project generation is
prominent in this repository, with tool pins changing across history, but
those proprietary tools are not installed. Prefer a focused open-source RTL
simulation or, where proportionate, Yosys/Verilator verification. If the
specific behavior genuinely cannot be observed without proprietary tools or
physical hardware, classify the case under the contract instead of treating
that as a missing generic package.

## Build and test layouts

The top-level, `library/`, and `projects/` Makefiles primarily package IP or
build FPGA projects. They often invoke Vivado or Quartus and are not broad
regression commands for this profile.

Portable testbenches are concentrated under paths such as:

```text
library/common/tb/
library/jesd204/tb/
library/axi_dmac/tb/
library/spi_engine/sim/
```

Historical wrapper scripts typically set a `SOURCE` list and source
`run_tb.sh`; their default branch invokes Icarus. Useful exploratory patterns
include:

```bash
SIMULATOR=iverilog bash library/common/tb/<wrapper>
SIMULATOR=iverilog bash library/jesd204/tb/<wrapper>
iverilog -g2012 -s <top> -I <include-dir> -o <tmp>/sim \
  <tmp>/tb.v <focused-repository-sources...>
vvp <tmp>/sim
verilator --lint-only -Wall <focused-repository-sources...>
yosys -p 'read_verilog -sv <sources>; hierarchy -check -top <top>; prep'
```

Select only the source closure needed by the target module. Vendor primitive
instantiations may need a small behavioral stub created inside the test script;
do not persist generated stubs or testbenches.

Repository wrappers may print `FAILED` while returning exit status zero. A
case-owned script must parse the dynamic simulator result, emit an exact target
signature, and return nonzero for the intended base failure. Do not accept the
wrapper's process status without checking its output.

## Observed validation routes

Direct profile probes established focused Icarus routes for both streaming
data-path transforms and AXI-lite register interfaces, with a nearby supported
configuration serving as a related invariant. The in-tree JESD204 scrambler
test also runs under Icarus in sampled 2018, 2021, and 2026 layouts.

These are verification-style examples, not expected outcomes for an individual
PR. Derive each case's trigger and assertions from its supplied context and
`gold.patch`.

## Case-owned preparation

`prepare_script` runs after the template checks out the requested base and
before the prepared baseline snapshot. It must be complete and may validate
the expected historical layout, create required generated files, or install a
commit-specific dependency. Usually no additional installation is needed for
a focused Icarus test.

Do not check out/reset commits, read/apply `gold.patch`, run the final test
scripts, or choose pass/fail inside `prepare_script`. Keep generated testbench
and simulator output creation in `test.sh` and `regression.sh`.

Each test script must:

- begin with `#!/usr/bin/env bash` and `set -euo pipefail`;
- create its own temporary directory and all HDL stimulus/testbench files;
- compile and run real RTL behavior in that invocation;
- use the same bytes on base and gold states;
- translate simulator assertions or parseable output into exit status;
- avoid static source/diff inspection as the result signal; and
- keep the regression meaningful, related, and distinct from the target test.

Watch for historical module renames, source-list changes, include paths, and
SystemVerilog features. Pass `-g2012` when the selected sources require them.
Do not place retries, alternate unrelated test routes, or broad project builds
in the scripts once a focused four-stage signal is established.

## Required Case validation

Render a case-owned prepared image from `hwe-hdl-iverilog11:v1` using the
complete `prepare_script`. Use the case-owned image name and build-context
paths supplied under `Current Case`; never retag or overwrite the repository
image.

The local executor must run all four stages in separate fresh containers:

| Stage | Script | Required result |
|---|---|---|
| `base_test` | `test.sh` | intended target failure |
| `base_regression` | `regression.sh` | pass |
| `gold_test` | `test.sh` | pass |
| `gold_regression` | `regression.sh` | pass |

Every prepared build and validation container uses local Docker, host
networking, workdir `/workspace/hdl`, `8 CPU`, and `64Gi` memory. Generation
alone is not acceptance; inspect every executor log, write the complete
contract-shaped `result.json`, and require independent local-Docker reverify.
Use the status meanings exactly as defined in
`skills/repo-template/references/case-validation-contract.md`.
