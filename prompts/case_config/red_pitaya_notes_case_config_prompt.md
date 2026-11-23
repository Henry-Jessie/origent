# pavel-demin/red-pitaya-notes Case-Configuration Addendum

This addendum supplements
`prompts/case_config/common_case_config_prompt.md`. The authoritative artifact
ownership, script rules, result schema, status definitions, and acceptance policy
remain in
`skills/repo-template/references/case-validation-contract.md`.

## Repository profile

Use the existing `oss-c-tcl-rtl` profile for every selected case.

- Template: `harness.repos.tcl.red_pitaya_notes:template`
- Repository image: `hwe-red-pitaya-notes-oss:v1`
- Workdir: `/workspace/red-pitaya-notes`
- Base OS: Ubuntu 22.04
- Available tools: GCC/G++, the GNU Arm hard-float cross compiler, Make, Tcl/Tk,
  Python 3 with NumPy/SciPy, Icarus Verilog, Verilator, Yosys, and the device-tree
  compiler
- All selected bases from February 2017 through June 2020 are in the full clone
  history and are ancestors of `origin/master`.
- Candidate commits do not contain gitlinks. Do not initialize submodules.

The history changes Xilinx/Vivado, Linux, U-Boot, and device-tree release tags, but
the portable verification surface remains C, Tcl, Python, and Verilog. Do not invent
a vendor-tool profile. Vivado, HSI, XSCT, and physical Red Pitaya hardware are not
available. Prefer a focused open-source simulation, compiled software harness, or
Tcl command-model test. If a behavior genuinely requires the proprietary tools or
physical hardware, classify the case under the contract rather than treating it as
a missing generic package.

## Historical layouts and verification routes

The top-level Makefile builds complete FPGA/boot images and invokes proprietary
Xilinx tools; it is not a portable regression command. Candidate changes commonly
fall into four testable groups:

1. Standalone RTL cores under `cores/*_v1_0/*.v`. Create a focused Icarus testbench
   inside the test script and exercise ready/valid, register, counter, pulse, or
   stream behavior. Verilator lint or Yosys elaboration may support the dynamic
   test but does not replace behavioral simulation.
2. Project Tcl under `projects/<name>/*.tcl`. When vendor block-design commands are
   the behavior, run the real Tcl script with a case-owned Tcl command model that
   records command invocations and maintains only the minimum object/property/net
   state required by the script. Assert the resulting modeled connectivity or
   configuration, not source spelling. Create the command model inside each test
   script.
3. Server/client C under `projects/*/{server,app,client}/*.c`. Compile and execute
   a focused harness against the production translation unit. Rename its `main`
   only when necessary and provide case-owned syscall/MMIO/socket/I2C stubs to
   observe externally meaningful calculations, protocol fields, or writes without
   requiring board hardware. Keep stubs in the test script's temporary directory.
4. Python clients. Import and invoke the affected behavior with lightweight
   case-owned mocks for GUI or device dependencies, then assert numeric or protocol
   results. The historical clients may use Python 2 syntax; a case-owned preparation
   step may perform a compatibility conversion in a generated copy when the tested
   semantics are unchanged, but must not rewrite the repository's target behavior.

Useful focused command shapes include:

```bash
iverilog -g2012 -s <tb> -o "$tmp/sim" "$tmp/tb.v" <focused sources>
vvp "$tmp/sim"
verilator --lint-only -Wall <focused sources>
yosys -p 'read_verilog -sv <sources>; hierarchy -check -top <top>; prep'
gcc -std=gnu11 -Wall -Wextra -I"$tmp" "$tmp/harness.c" -lm -o "$tmp/test"
tclsh "$tmp/model_test.tcl"
python3 "$tmp/runtime_test.py"
```

Some RTL modules use Xilinx primitives or IP interfaces. Supply the smallest
behavioral stub needed by the focused simulation inside the script. Some C programs
assume `/dev/mem`, I2C devices, network sockets, or GUI libraries; intercept those
boundaries and execute the repaired logic instead of probing host hardware.

## Case-owned preparation and scripts

`prepare_script` runs after checkout and before the prepared snapshot. Usually it
only validates the expected paths. It may perform commit-specific dependency setup
or generate durable build inputs when required, but it must be complete and must
not apply/read `gold.patch`, switch commits, run the final tests, or select an
outcome.

Both `test.sh` and `regression.sh` must begin with the required Bash prologue,
create all harness/testbench/stub/output files under their own temporary directory,
run real compiled, simulated, or interpreted behavior, and convert assertions to
exit status. They must be self-contained and byte-identical on base and gold.
Avoid deciding results from source text, diffs, command counts without modeled
semantics, or exact implementation details. The regression must exercise related
behavior that is distinct from the repaired target.

For Tcl command modeling, fail on unknown commands unless they are explicitly
irrelevant to the focused state. This prevents a permissive no-op model from making
the test meaningless. For server harnesses, verify observable values or calls and
distinguish the intended base failure from unrelated compilation or stub errors.

## Required local validation

Render a case-owned prepared image from `hwe-red-pitaya-notes-oss:v1` using the
complete `prepare_script`. Use the supplied case-owned image and build-context
paths. The local executor must run all four stages in separate fresh containers
with host networking, `/workspace/red-pitaya-notes`, `8 CPU`, and `64Gi`:

| Stage | Script | Required result |
|---|---|---|
| `base_test` | `test.sh` | intended target failure |
| `base_regression` | `regression.sh` | pass |
| `gold_test` | `test.sh` | pass |
| `gold_regression` | `regression.sh` | pass |

Inspect all executor logs and write the complete contract-shaped `result.json`.
Use status meanings exactly as defined by the case-validation contract. Generation
alone is not acceptance; the result must also pass independent local-Docker
reverification.
