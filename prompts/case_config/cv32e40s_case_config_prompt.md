# CV32E40S Case-Configuration Addendum

This addendum applies only to `openhwgroup/cv32e40s`. The common Case Worker
prompt and the HWE Case Validation Contract remain authoritative.

## Repository Profile

Select the existing `sv-oss` profile for every selected CV32E40S candidate.
The 73 candidate bases span 2021-07 through 2023-11, but all use the same
self-contained SystemVerilog source/manifest layout, have no submodules, and
have no durable toolchain or dependency boundary. The repository-level image
is `hwe-cv32e40s-sv-oss:v1` and the workdir is `/workspace/cv32e40s`.

The profile provides:

- Verilator 5.020 and Icarus Verilog 12.0 for dynamic SystemVerilog tests;
- Yosys 0.33 with Z3 and Boolector for focused synthesizable or formal routes;
- `riscv64-unknown-elf-gcc` 13.2 and binutils, which support RV32 builds with
  flags such as `-march=rv32imc -mabi=ilp32`;
- host GCC/G++, Make, Python, Perl, Git, patch, and standard shell utilities;
- `DESIGN_RTL_DIR=/workspace/cv32e40s/rtl` and
  `RISCV_PREFIX=riscv64-unknown-elf-`.

## Repository Layout and Verification Strategy

The source entry point is `cv32e40s_manifest.flist`. It references `rtl/`,
`bhv/`, `bhv/include/`, and `sva/` through `DESIGN_RTL_DIR`. The upstream
repository explicitly does not include its full UVM verification environment;
that environment lives in the separate `core-v-verif` project and historically
uses commercial simulators. Do not assume that external environment or a
commercial simulator is present.

Most candidate patches are amenable to a smaller self-contained dynamic test:

- compile `rtl/include/cv32e40s_pkg.sv` before a package-dependent target;
- instantiate the smallest affected RTL module and drive its public ports;
- use `verilator --binary --timing -Wno-fatal -sv --top-module <tb>` for
  package-heavy, sequential, interface, or struct-based tests;
- use `iverilog -g2012 -s <tb>` plus `vvp` for simple leaf modules that Icarus
  can parse at the selected base;
- use a focused Yosys/SAT flow only when the selected module and syntax are
  supported and the result is an actual behavioral property;
- use the RISC-V cross compiler when a small instruction image is genuinely
  needed by the dynamic harness.

The persisted `test.sh` and `regression.sh` must each create their testbench,
stimulus, linker script, program, and build directory under `mktemp -d`, install
an EXIT trap, compile and run the design, and use the simulator or execution
result as the signal. Do not persist auxiliary test files in the repository.
Pass explicit source files in dependency order rather than compiling all SVA or
the full manifest when a focused module test is sufficient.

Useful command shapes are:

```bash
verilator --binary --timing -Wno-fatal -sv \
  --top-module tb --Mdir "$tmpdir/obj_dir" \
  rtl/include/cv32e40s_pkg.sv rtl/<target>.sv "$tmpdir/tb.sv"
"$tmpdir/obj_dir/Vtb"

iverilog -g2012 -s tb -o "$tmpdir/test.vvp" \
  rtl/<leaf>.sv "$tmpdir/tb.sv"
vvp "$tmpdir/test.vvp"

riscv64-unknown-elf-gcc -march=rv32imc -mabi=ilp32 \
  -nostdlib -ffreestanding <case-specific inputs>
```

## Preparation and Historical Traps

Keep `prepare_script` complete but minimal. It runs after the outer executor
checks out `base_sha`; it must not check out or reset Git, apply the gold patch,
or decide outcomes. For most module-level cases, preparation should verify the
chosen tools and source paths and create no repository-owned build products.
Install or generate a commit-specific dependency in `prepare_script` only when
the test genuinely needs it.

Account for these history details:

- module ports, package type capitalization, typedefs, and manifest members
  change across the selected history; inspect the exact base with `git show`;
- Icarus does not parse every historical package construct; Verilator is the
  preferred fallback for package-heavy code;
- even Verilator can reject a valid historical coding style, especially mixed
  continuous and procedural assignments to different bits of one packed
  signal. Try an evidence-backed alternate dynamic route, but do not turn an
  unrelated compiler rejection into the intended base failure;
- Verilator warnings in historical RTL are common. `-Wno-fatal` permits known
  warnings, but compilation errors remain errors;
- the external `core-v-verif` environment and commercial Xcelium/Questa/VCS
  flows are not repository-profile capabilities;
- SVA files use UVM reporting macros and may require unavailable external
  infrastructure. Prefer an equivalent observable module-level behavior when
  it is faithful to the PR;
- a compile-only difference is not sufficient unless compilation itself is the
  public behavior and the base failure is the intended signal under the Case
  Validation Contract.

Use `gold.patch` only to understand the behavioral delta. Test observable
behavior and avoid checking source text, hierarchy names, diff contents, or a
particular golden implementation. A regression should exercise a nearby
invariant that remains valid in both states, not duplicate the repaired path.

## Required Validation

Supply the complete case-owned `prepare_script` when rendering the prepared
image. Use the case-owned image name, local Docker runtime, the template
workdir, host networking, and `8 CPU / 64Gi` for every fresh container. Run the
same persisted script bytes through all four required stages:

| Stage | Required result |
|---|---|
| `base_test` | intended behavioral `fail` with the target signature |
| `base_regression` | `pass` |
| `gold_test` | `pass` with the target pass signature |
| `gold_regression` | `pass` |

Do not report `success` for a missing dependency, simulator parse/elaboration
error, patch failure, or unrelated assertion. Use the exact status definitions,
failure enums, result schema, script restrictions, and acceptance rules in
`repo-template/references/case-validation-contract.md`.
