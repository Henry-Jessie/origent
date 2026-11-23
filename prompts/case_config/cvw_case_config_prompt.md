# CVW Case-Configuration Addendum

Use this addendum with `prompts/case_config/common_case_config_prompt.md` and
the authoritative status and artifact rules in
`skills/repo-template/references/case-validation-contract.md`.

## Repository Profile

Repository: `openhwgroup/cvw`

Workdir: `/workspace/cvw`

Select the existing profile `verilator5-riscv-gcc13` for every CVW candidate.
Its repository-level image is `hwe-cvw-verilator5-riscv-gcc13:v1`. Prepared
images must still use the case-owned image name supplied under `Current Case`.

The one-profile choice is evidence-based. The selected candidate set contains
156 rows and 155 unique base commits from 2023-01-29 through 2026-05-22. The
history changes source and regression layouts, but not in a way that requires
incompatible base toolchains. The image provides:

- Verilator 5.036, satisfying the historical 5.0+ requirement and the later
  documented 5.021+ requirement;
- Icarus Verilog 12.0 for focused SystemVerilog simulations that fit its
  supported language subset;
- RISC-V unknown-elf GCC/binutils 13.2 with both `riscv64-unknown-elf-*` and
  compatibility `riscv32-unknown-elf-*` command names;
- native GCC/G++, Make, Autotools, CMake/Ninja, Python 3.12, and uv 0.8.13.

The template has generic fetch-by-SHA checkout support because some historical
PR base commits are no longer reachable from the current `main` history. Do not
replace the supplied base with a PR head.

## Build and Verification Layouts

CVW is primarily SystemVerilog with Make, Python regression launchers, RISC-V
assembly/C tests, and open-source or commercial simulators. Detect paths after
checkout instead of assuming the current tree layout:

- the earliest selected commits use `pipelined/` RTL and
  `pipelined/regression/regression-wally`;
- later 2023 and early 2024 commits use top-level `src/`, `testbench/`, and
  `sim/regression-wally`;
- commits from roughly spring 2024 onward use `bin/regression-wally`, `bin/wsim`,
  and `sim/verilator/Makefile`;
- the newest epoch adds `pyproject.toml` and `uv.lock`.

Older configuration uses `wally-config.vh` macros. Newer modules commonly
`import cvw::*` and accept a `cvw_t P` parameter. A focused temporary testbench
may provide a minimal package or macro header containing only the fields needed
by the actual module under test. It must compile and execute the repository RTL;
do not reduce the result to a static source-text check.

Useful focused command patterns include:

```bash
iverilog -g2012 -I "$tmpdir" -s tb -o "$tmpdir/sim" \
  "$tmpdir/stubs.sv" path/to/repository_module.sv "$tmpdir/tb.sv"
vvp "$tmpdir/sim"
```

```bash
verilator --binary --timing -Wno-fatal --top-module tb \
  --Mdir "$tmpdir/obj_dir" \
  "$tmpdir/cvw_pkg.sv" path/to/repository_module.sv "$tmpdir/tb.sv" \
  -o case_sim
"$tmpdir/obj_dir/case_sim"
```

For firmware or architectural stimulus, use the installed cross compiler with
an explicit ISA and ABI, for example
`riscv64-unknown-elf-gcc -march=rv32i -mabi=ilp32`. Keep such builds focused;
full RISCOF, Linux, FPGA, and book-wide regressions are usually disproportionate
for one repaired behavior.

## Preparation Guidance and Traps

`prepare_script` runs after the exact base checkout and while the original Git
metadata is still available. It must perform every commit-specific dependency,
configuration, generated-code, and submodule step needed by both scripts.
Initialize only the submodules required by the selected verification route. For
example, a full recent Verilator build may require a referenced `addins/`
gitlink, while a standalone RTL-module test normally does not.

Do not source `setup.sh` blindly. Historical versions embed local commercial
EDA paths and license-server assumptions; recent versions also expect a complete
`/opt/riscv/site-setup.sh` environment and may install pre-commit hooks. The
profile already exports stable `WALLY=/workspace/cvw`, `RISCV=/opt/riscv`, and
the open-source tool paths. Add only the setup needed by the case.

Questa/ModelSim, ImperasDV, Synopsys tools, FPGA hardware, and institutional
license services are not supplied by this profile. Select an open-source dynamic
route when it can observe the repaired behavior. If the case genuinely requires
an unavailable proprietary or physical resource and no proportional open-source
route exists, classify it under the contract instead of disguising the missing
dependency as a target failure.

Verilator is preferred for timing, packages, packed structs, and parameterized
CVW modules. Icarus is often faster for self-contained modules with simpler
SystemVerilog. Warnings are not a result signal by themselves; assert observable
outputs, protocol timing, architectural decode, or executed software behavior.

## Test and Regression Scripts

`test.sh` and `regression.sh` must each begin with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

Both scripts must create every auxiliary package, macro header, stub, testbench,
stimulus, build directory, and expected-output file under a temporary directory
at runtime, then run a real compile and simulation or software execution. Do not
persist helper files in the artifact directory. Stubs may model unrelated
pipeline registers or muxes, but the repaired repository module itself must be
compiled and exercised.

Keep the regression meaningfully related but distinct: examples include a legal
neighboring instruction when testing an illegal decode, an adjacent compressed
operation when testing decompression, or an unaffected state transition when
testing a peripheral FSM. Do not duplicate the target assertion.

Use a precise behavioral marker for the intended base failure and another for
the gold pass. An unrelated compile error is `error`, not the expected `fail`.
The required matrix is:

| Stage | State | Script | Expected |
|---|---|---|---|
| `base_test` | base | `test.sh` | intended target `fail` |
| `base_regression` | base | `regression.sh` | `pass` |
| `gold_test` | base plus `gold.patch` | `test.sh` | `pass` |
| `gold_regression` | base plus `gold.patch` | `regression.sh` | `pass` |

The local executor owns checkout, patch application, prepared-image construction,
and fresh-container restoration. Run it once using the common prompt's exact
command. Every prepared-image build and each of the four stage containers must
use local Docker, host networking, `/workspace/cvw`, 8 CPUs, and 64 GiB memory.

Use `success`, `task_quality_issue`, `uncreatable`, and
`repo_template_needs_update` only with the meanings defined in
`skills/repo-template/references/case-validation-contract.md`.
Generation alone is not acceptance; mechanical acceptance and independent
local-Docker reverify are still required.
