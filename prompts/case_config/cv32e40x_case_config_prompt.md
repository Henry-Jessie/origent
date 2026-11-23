# CV32E40X Case-Configuration Addendum

This addendum supplements `prompts/case_config/common_case_config_prompt.md` for
`openhwgroup/cv32e40x`. The common prompt and
`skills/repo-template/references/case-validation-contract.md` remain
authoritative for artifact ownership, script rules, result fields, statuses, and
acceptance.

## Repository Profile

Use the existing `sv-open-tools` profile for every admitted candidate in the
current March 2021 through November 2023 history. The repository-level image is
`hwe-cv32e40x-sv-open-tools:v1`, and its workdir is
`/workspace/cv32e40x`.

The profile provides:

- Ubuntu 24.04, Git, Make, GCC/G++, Clang, CMake, Ninja, Python, and Perl;
- Verilator 5.020, Icarus Verilog 12.0, and Yosys 0.33;
- RISC-V ELF GCC/binutils 13.2.0 under the `riscv64-unknown-elf-*` command names;
  and
- the full CV32E40X Git history with all selected base commits reachable.

The selected candidates have no submodules and no repository-owned simulator or
verification dependency epoch that justifies another profile. Do not invent a
profile or initialize submodules in a case.

## Build and Verification Shape

CV32E40X is SystemVerilog RTL for a RISC-V core. The repository supplies
`cv32e40x_manifest.flist`, `rtl/`, `bhv/`, and `sva/`, but explicitly keeps its
full verification environment in the separate `openhwgroup/core-v-verif`
repository. Do not assume an in-repository Make regression exists. Prefer a
focused, self-contained Verilator testbench for the changed decoder, datapath,
controller, interface, or sequencer behavior.

Useful command shapes include:

```bash
verilator --binary --timing -j 1 -Wno-fatal -Wno-BLKANDNBLK --top-module tb \
  --Mdir "$tmpdir/obj" \
  rtl/include/cv32e40x_pkg.sv <needed-rtl-files> "$tmpdir/tb.sv"
"$tmpdir/obj/Vtb"
```

```bash
iverilog -g2012 -s tb -o "$tmpdir/sim.vvp" \
  rtl/include/cv32e40x_pkg.sv <needed-rtl-files> "$tmpdir/tb.sv"
vvp "$tmpdir/sim.vvp"
```

Use Icarus only after confirming that the selected commit's package/type syntax is
supported; Verilator is the preferred route for structured package types and more
complete SystemVerilog. Compile `rtl/include/cv32e40x_pkg.sv` before modules that
import it. Add only the direct transitive RTL dependencies required by the target
module. `-Wno-fatal` may suppress unrelated historical lint warnings, but the test
must still fail on its own explicit behavioral assertion.

For instruction-level behavior, drive raw instruction words through a decoder or a
small core-facing harness and check decoded controls, handshakes, state transitions,
or architectural outputs. For sequential blocks, reset the DUT and exercise real
clock/ready/valid/kill timing. For combinational decoders and ALU operations, cover
the repaired instruction plus a distinct existing instruction in the regression.
For protocol fixes, check the observable request/response sequence over multiple
cycles rather than an internal implementation signal.

When firmware is genuinely needed, create all source, linker script, and binary
conversion inputs under a temporary directory inside the invoking script. The
profile's RISC-V compiler supports small freestanding RV32 programs; select
`-march` and `-mabi` from the checked-out commit's implemented ISA rather than
assuming current master. A large external `core-v-verif` checkout is not the
default preparation route and must not replace a proportional focused test.

## Historical Traps

- The manifest and RTL filenames change across history, including
  `if_c_obi.sv`/`cv32e40x_if_c_obi.sv`, `if_xif.sv`/`cv32e40x_if_xif.sv`, and RVFI
  trace files. Inspect the selected base tree and never copy a source list from a
  different commit.
- `cv32e40x_manifest.flist` expects `DESIGN_RTL_DIR` when used directly. A focused
  command may instead enumerate the package and required modules explicitly.
- The upstream UVM environment is external. Do not compile `sva/` wholesale or
  claim an assertion regression when the required UVM packages are unavailable.
- Parameters and package enum names evolve (`B_EXT`, `ZC_EXT`, `A_EXT`, `RV32`,
  interface structs, and instruction response types). Instantiate the exact
  checked-out interface. Prefer raw numeric stimulus when a gold patch introduces
  a new enum identifier that does not exist on base.
- Historical RTL emits warnings about incomplete cases, width conversions, or
  unused signals. Warnings alone are not a target failure. Compilation errors are
  `error`, not the expected base `fail`.
- Some March 2021-era CSR storage uses intentional blocking and nonblocking
  assignments that Verilator 5.020 diagnoses as `BLKANDNBLK`. For a focused
  test of that historical RTL, pass `-Wno-BLKANDNBLK` together with
  `-Wno-fatal`; do not treat the compatibility diagnostic as target behavior.
- Verilator 5.020 can abort at process shutdown with `attempted to destroy locked
  Thread Pool` when `--binary` uses `-j 0` or another parallel build setting.
  Use `-j 1` for focused Case compilation; do not use `-j 0`.
- None of the selected commits requires submodule initialization. Do not add
  network dependency installation to `test.sh` or `regression.sh`.

## Case-Owned Preparation and Scripts

`prepare_script` runs after checkout and must contain every commit-specific setup
step. For most focused module tests, preparation should only validate the selected
tree and tool availability; the self-contained test scripts should create their
temporary testbench at runtime. Do not check out or reset commits, apply or inspect
the gold patch, or embed pass/fail selection in preparation.

The prepared source is intentionally committed as a local snapshot after the
upstream base is checked out. Therefore `git rev-parse HEAD` is a synthetic
snapshot commit and must not be compared with the upstream `base_sha`. If a Case
needs to record the upstream identity, use the supplied Case metadata or
`/opt/repoenv/base_commit.txt`; never fail preparation because snapshot `HEAD`
differs from `base_sha`.

Both `test.sh` and `regression.sh` must start with:

```bash
#!/usr/bin/env bash
set -euo pipefail
ulimit -c 0
```

Disabling core dumps prevents an intended Verilator assertion failure from writing
a large core into the case container. Use `mktemp -d` plus a cleanup trap, and create every auxiliary testbench,
stimulus, memory image, or linker input within that temporary directory. Persist
exactly the two required scripts. The target script must dynamically expose the
repaired behavior and emit stable, distinct base-failure and gold-pass signatures.
The regression must exercise meaningful related behavior and must not duplicate
the target stimulus.

In a Verilator testbench, do not place a FAIL block after a successful `$finish`
without a mutually exclusive `else`: Verilator records the finish request but may
execute following statements in the same initial block before terminating. Structure
PASS and FAIL paths as `if (...) begin ... $finish; end else begin ... $fatal; end`,
or have the shell convert a parsed dynamic simulator marker into the intended exit
status. Confirm that a PASS marker is never followed by a FAIL marker in the same
stage log.

## Required Validation

Run the supplied local executor exactly once for the case-owned prepared image.
It must use profile `sv-open-tools`, workdir `/workspace/cv32e40x`, host
networking, and `8 CPU / 64Gi`. Confirm all four fresh-container outcomes:

| Stage | Required outcome |
|---|---|
| `base_test` | intended behavioral failure with the recorded base signature |
| `base_regression` | pass |
| `gold_test` | pass with the recorded gold signature |
| `gold_regression` | pass |

Use the status definitions and failure-stage enums directly from
`skills/repo-template/references/case-validation-contract.md`. In
particular, do not report `success` for a compile failure, missing dependency,
unrelated simulator error, static source check, or a generation-only result.
