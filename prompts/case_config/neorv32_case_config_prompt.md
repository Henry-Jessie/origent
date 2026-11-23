# NEORV32 Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract owns the artifact schema, script restrictions, four-session matrix,
status meanings, and acceptance rules.

## Repository Profile

Repository: `stnolting/neorv32`

Template: `harness.repos.vhdl.neorv32:template`

Workdir: `/workspace/neorv32`

Use the single `ghdl6-riscv15` profile for all selected commits:

- image: `hwe-neorv32-ghdl6-rv15:v1`
- GHDL: `6.0.0`, mcode backend
- RISC-V GCC: xPack `15.2.0-1`

The profile exposes both `riscv-none-elf-*` and the historical
`riscv32-unknown-elf-*` command names. The selected history does not require a
second toolchain profile; commit-specific preparation handles repository layout
and Makefile differences.

## Historical Simulation Layouts

Inspect the checked-out commit rather than selecting commands from a date:

- `sim/simple/ghdl.setup.sh` means the historical simple flow. Its top-level
  testbench is `neorv32_tb_simple`, with GHDL work files under
  `sim/simple/build`.
- `sim/ghdl.setup.sh` means the short transition flow. Its top-level testbench
  is `neorv32_tb`, with work files under `sim/build`.
- A standalone `sim/ghdl.sh` without `sim/ghdl.setup.sh` means the unified
  VHDL-2008 flow. It imports VHDL recursively from `rtl/core` and `sim`,
  elaborates `neorv32_tb`, and writes work files under `sim/build`.

These scripts are not executable at every commit. Invoke them with `bash` and
test their presence with `-f`, not `-x`.

The template's default preparation analyzes and elaborates the appropriate
testbench without running a full 10 ms processor regression. A case-owned
`prepare_script` replaces that default setup completely, so it must repeat every
dependency, generated-software-image, GHDL analysis, and elaboration step needed
by both test scripts.

The prepared image contains a GHDL work library analyzed from the base state.
Because the outer driver applies `gold.patch` after that image is built, either
test script must re-analyze the current versions of every package or RTL module
that its focused testbench depends on when those files may be changed by the
patch. Use the layout's existing VHDL standard and work directory. Otherwise
GHDL can reject the gold state with a stale-library message such as “file has
changed and must be reanalysed.” Upload and execute the same script bytes on the
base and gold states; do not solve this by rebuilding only the gold case.

## Software Image Preparation

Many processor simulations consume the tracked
`rtl/core/neorv32_application_image.vhd`. When a case needs custom software,
build the relevant application during `prepare_script`, for example with a
narrow `make -C sw/example/<example> ... clean_all all` command. Remove the
matching GHDL build directory and analyze/elaborate again after generating the
application image so the simulator does not reuse stale work files.

GCC 15 requires explicit ISA subsets that older toolchains accepted
implicitly. Inspect `MARCH` and its use in `sw/common/common.mk`:

- very old Makefiles store the complete option, such as
  `MARCH=-march=rv32i`; override with a complete value such as
  `MARCH=-march=rv32i_zicsr_zifencei`;
- later Makefiles add `-march=` themselves; when their default is `rv32i` or
  `rv32i_zicsr`, use a value such as
  `MARCH=rv32i_zicsr_zifencei`;
- keep any additional extensions required by the selected example rather than
  blindly replacing its intended ISA.

Do not initialize repository submodules by default. Some historical commits
contain a submodule for RISC-V architecture tests, but the normal GHDL and
processor-check flows do not use it. Initialize a specific submodule only when
the chosen dynamic verification genuinely depends on it.

## Dynamic Verification Guidance

Prefer a focused GHDL testbench or a narrowly scoped software-driven simulation
that observes the behavior changed by the PR. `test.sh` and `regression.sh`
must create temporary testbench or stimulus files internally; do not persist
auxiliary test files beside the two scripts.

Useful starting points include:

- direct `ghdl -m` and `ghdl -r` of `neorv32_tb_simple` or `neorv32_tb`;
- a short `--stop-time` for reset, elaboration, or local peripheral behavior;
- `sw/example/processor_check` when the target behavior is already covered by
  its runtime checks;
- an existing peripheral example when it provides a smaller observable signal
  than the full processor check.

Do not shorten a processor simulation past the point where its success or
failure marker is emitted. The historical full processor check can require the
repository's 10 ms stop-time and several minutes of wall-clock time. Keep each
script under the contract's 1,200-second limit and prefer a targeted test when
it gives the same behavioral evidence.

Do not use the aggregate processor-check exit code when unrelated checks fail
identically on base and gold. Capture the named target check from the dynamic
UART or simulator output and make the script's exit status reflect that check;
use a separate known-clean related signal for `regression.sh`.

Compilation or elaboration alone is useful during preparation, but `test.sh`
must demonstrate the repaired behavior dynamically. `regression.sh` must
exercise meaningful related behavior that is expected to remain valid on both
patch states; it cannot be a no-op or a duplicate of `test.sh`.

If `gold.patch` cannot be applied because a binary diff lacks reconstructible
content, classify the instance as `task_quality_issue`. Do not treat it as a
profile failure and do not fetch the PR head as a substitute for the supplied
patch.

## Prepared Case Resources

Render every case with a case-owned image. Use the local executor so the same
prepared image supplies four fresh `8 CPU / 64Gi` containers for the validation
matrix required by the case contract.
