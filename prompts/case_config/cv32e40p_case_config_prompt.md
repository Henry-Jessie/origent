# openhwgroup/cv32e40p Case-Configuration Addendum

This addendum applies only to openhwgroup/cv32e40p. Follow
prompts/case_config/common_case_config_prompt.md and the status definitions in
skills/repo-template/references/case-validation-contract.md; those
documents remain authoritative for artifact ownership, script restrictions, result
schema, failure classification, the four-stage matrix, and acceptance.

## Repository profile

Use the explicit profile verilator5-riscv15.

- Repository-level image: hwe-cv32e40p-verilator5-rv15:v2
- Workdir: /workspace/cv32e40p
- Base OS: Ubuntu 24.04
- Main tools: Verilator 5.050, Icarus Verilog 12.0, Yosys 0.33, GCC/G++ 13,
  Python 3.12, and xPack RISC-V GCC/newlib 15.2
- RISC-V command prefixes: both riscv-none-elf-* and the historical
  riscv32-unknown-elf-* aliases are available

All 93 selected candidates (88 unique base commits, 2019-02 through 2024-04) use
this profile. Old, middle, and recent default-preparation probes passed with this
one toolchain; the source-tree changes do not require distinct base images. No
selected history probe required Git submodules.

## Historical source and dependency layouts

Inspect the exact base commit before choosing paths.

- Early RI5CY-era commits use rtl/riscv_*.sv,
  rtl/include/riscv_defines.sv, tb/, and sometimes
  verilator-model/Makefile.
- During the 2020 rename, paths transition to rtl/cv32e40p_*.sv and packages
  such as rtl/include/cv32e40p_pkg.sv. Some commits contain a mixture of old
  and new names.
- Later commits use example_tb/core/Makefile and
  cv32e40p_manifest.flist. Set DESIGN_RTL_DIR to "$PWD/rtl" before consuming
  that manifest.
- Pre-vendorization Bender.yml and Makefiles describe fpnew,
  common_cells, or tech_cells_generic, but those dependency sources may not
  exist in the checkout. Recent commits vendor common-cells and FPnew under
  rtl/vendor/.
- The repository's ModelSim/Questa, commercial lint, SLEC, and formal targets
  are not available. Use an open-source focused verification route unless the
  target behavior genuinely requires an unavailable commercial flow.
- Some 2022-era bhv/cv32e40p_instr_trace.svh revisions use SystemVerilog class
  queues and mixed blocking field writes/nonblocking class-handle assignment.
  Verilator 5.050 advances only to a BLKANDNBLK rejection. Do not
  rewrite the target tracer in prepare_script to accommodate the simulator. If
  the repaired behavior genuinely requires this tracer, treat the unavailable
  ModelSim/Questa flow according to the contract's external-infrastructure
  status rather than calling the documented profile incomplete.
- The pinned Verilator 5.050 does support later bhv/cv32e40p_rvfi.sv class
  methods that access enclosing module state; this is why the profile does not
  use Ubuntu's older 5.020 package as its active verilator command.

The early riscv_defines.sv and some middle cv32e40p_pkg.sv revisions refer
to fpnew_pkg::OP_BITS, FP_FORMAT_BITS, and INT_FORMAT_BITS even for a
non-FPU unit. For a focused non-FPU test, a self-contained test script may make
a temporary fpnew_pkg shim defining only those parameters and compile it
before the repository packages. For an FPU behavior test or a whole-core flow,
that shim is not sufficient: the case-owned prepare_script must obtain the
matching FPnew/common-cells sources indicated by the exact commit or use
already-vendored sources.

Do not initialize submodules speculatively. Do not assume that a current
manifest or filename exists at an old base.

## Focused verification patterns

Prefer the smallest dynamic route that exposes the patched behavior.

- Purely combinational units such as the compressed decoder, main decoder, ALU,
  multiplier, and controller-side decode logic can be instantiated in a
  temporary SystemVerilog testbench. Drive real inputs, advance simulation, and
  assert observable outputs.
- Verilator is the most reliable common simulator across these commits. A useful
  pattern is Verilator --binary --timing -Wno-fatal --top-module tb with an
  isolated --Mdir, packages in dependency order, the target RTL, and the
  temporary testbench; then run the generated Vtb executable.
- Compile package files before modules. Typical CV32E40P order is
  cv32e40p_apu_core_pkg.sv, cv32e40p_fpu_pkg.sv when present,
  cv32e40p_pkg.sv, then the target module. RI5CY-era units normally need
  riscv_defines.sv first. Some rename-era commits instead provide
  cv32e40p_apu_core_package.sv; inspect and compile the exact existing package
  filename rather than assuming the later _pkg spelling.
- Include behavioral support modules instantiated by the selected RTL. In
  particular, older clock-gated units commonly require
  bhv/cv32e40p_sim_clock_gate.sv; an unresolved cv32e40p_clock_gate is a
  case-script source-list error when that file exists in the checkout, not a
  missing repository-profile capability.
- For a direct top-module C++ harness, use Verilator --cc --exe --build;
  explicitly initialize every relevant input before eval().
- Icarus Verilog is useful for simple benches, but fall back to Verilator when
  the historical package or SystemVerilog syntax exceeds Icarus support.
- Firmware-backed tests can use the installed standard RV32 compiler with
  -march=rv32imc -mabi=ilp32. Historical -march=rv32imxpulpv2 and
  -mnohwloop options belonged to the old PULP compiler and are not supported
  by the standard xPack toolchain. Do not silently weaken a test that truly
  depends on those extensions; choose an HDL-level signal route or report the
  evidence under the contract's status rules.
- Tracer and RVFI patches often require more surrounding behavioral modules
  than a decoder unit test. Keep the test focused, but compile the exact package
  and wrapper dependencies named by that commit.

test.sh and regression.sh must each create all temporary benches, C++
harnesses, firmware, and generated inputs internally (normally under
mktemp -d with a cleanup trap). Do not persist auxiliary test sources.
Compilation alone is insufficient: run the resulting simulation or executable
and assert the repaired observable behavior. The regression must exercise a
meaningful nearby legal instruction, pipeline invariant, or interface behavior,
not duplicate the target test.

In a Verilator initial block, do not put $finish in a success branch and then
place an unconditional $fatal later in the same block: the generated model can
execute the later statement before processing finish. Use a complete if/else
for pass versus failure, followed by one final $finish, so a printed gold marker
also returns exit status zero.

## Case-owned preparation and execution

The prepare_script runs after checkout while the repository still has its
source-baseline Git snapshot. It must perform all commit-specific dependency
fetching, generation, and configuration needed by both scripts. It must not
apply the gold patch, change commits, decide pass/fail, or embed the test and
regression commands. A unit-level case with no external dependency may limit
preparation to explicit tool/version and required-file checks.

Use a unique case-owned prepared image. Let the supplied local executor render
it from the selected profile and recorded complete prepare_script; do not
reuse the repository-level image as the case result.

The required matrix remains:

| Stage | Patch state | Expected |
|---|---|---|
| base_test | base | intended target failure |
| base_regression | base | pass |
| gold_test | base plus gold patch | pass |
| gold_regression | base plus gold patch | pass |

Every stage must run through the supplied executor in its own fresh local Docker
container with host networking, 8 CPUs, 64 GiB memory, and the template workdir.
Use exact semantic target markers that distinguish the observed base behavior
from the repaired behavior. Consult the case-validation contract directly when
choosing success, task_quality_issue, uncreatable, or
repo_template_needs_update.
