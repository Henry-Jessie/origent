# The-OpenROAD-Project/OpenLane Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract owns artifact ownership, script restrictions, the four-container
matrix, result fields, status meanings, and acceptance.

## Repository profile

Repository: `The-OpenROAD-Project/OpenLane`

Template: `harness.repos.python.openlane:template`

Workdir: `/workspace/openlane`

MUST use `legacy-2021-openlane` (`hwe-openlane-legacy-2021:v1`) for commits
before the December 2021 OpenROAD/OpenDB update (the checked-out tree still
uses the older `dbITerm_*` Python bindings). MUST use `centos7-openlane-eda`
(`hwe-openlane-centos7-eda:v1`) for later commits; it is based on
`efabless/openlane:superstable` and supplies the maintained OpenROAD/OpenSTA,
Yosys, Verilator, Magic, KLayout, Tcl, Python, and support libraries described
by `dependencies/tool_metadata.yml`. Choose by the checked-out metadata and
API usage rather than PR date alone: branch bases and backports can differ.

The base profile contains a full-history clone at `/workspace/openlane`. A
prepared case image checks out `base_sha`, runs the complete case-owned
`prepare_script`, and snapshots that prepared tree. Do not put a checkout,
dependency installation, patch application, or candidate-specific setup in the
test scripts.

## Build and flow surface

OpenLane is a Python/Tcl RTL-to-GDS flow. Historical commits may have either
the early `docker_build/` layout or the later `docker/` layout; all selected
commits expose `flow.tcl`, `scripts/`, and `designs/`; `env.py` appears after
the earliest epoch. Python support
uses Python 3.6 with Click and PyYAML; later requirements also mention
XlsxWriter, `install`, and optional `libparse-python`. The prepared image already
contains the durable EDA executables and Tcl package path. Install only an
additional small dependency that the chosen case demonstrably needs, in
`prepare_script`.

Useful executable entry points include:

- `./flow.tcl -design <design> -tag <tag> -overwrite` for a focused flow (avoid
  full PDK hardening unless the case proves the PDK is available).
- `python3 env.py tool-list`, `python3 scripts/<utility>.py`, and the Tcl
  procedures under `scripts/tcl_commands/` for Python/Tcl behavior.
- `openroad -version`, `sta -version`, `yosys -V`, and `verilator --version` to
  confirm the prepared toolchain. Small OpenROAD/STA/Yosys scripts with
  temporary DEF/LEF/Verilog/SDC inputs are preferred to a full regression.
- Existing issue regressions under `tests/` and `run_designs.py` may be useful,
  but select one narrow route and avoid unrelated aggregate failures.

## Preparation and historical traps

The case-owned `prepare_script` must start with the contract's bash prologue and
must perform every commit-specific setup after checkout. Inspect the checked-out
tree before choosing commands. Early rows can use `docker_build/` and old Tcl
step names; 2021--2023 rows use `docker/`, `dependencies/tool_metadata.yml`,
and `dependencies/python/*`. The repository's Docker/PDK orchestration is not
available inside case containers, so do not invoke `make openlane`, `make pdk`,
or a host-mounted PDK unless the prepared image and case evidence establish that
it is self-contained. Submodules are not initialized globally. The original
clone metadata remains available while `prepare_script` runs, so initialize
only `designs/ci` (or another declared submodule) there when the checked-out
commit and selected test require it.

Both persisted test scripts must create all temporary HDL, Tcl, DEF/LEF, SDC,
configuration, and expected-output files internally. They must run a real
dynamic verification command and use exit status as the primary signal. A
source grep, diff, version-only probe, or import-only check is not a behavioral
test. `test.sh` must fail on the base state with the intended signal and pass
after `gold.patch`; `regression.sh` must exercise a related invariant that passes
on both states and is not a duplicate. Keep each script within the 1,200-second
stage allowance and emit parseable `HWE_BENCH_RESULTS_START/END` markers when
practical.

The legacy profile's OpenROAD/OpenSTA parsers are stricter than the modern
profile. Do not assume that a minimal fixture accepted by current tools is
valid there: a legacy LEF must use syntax supported by that parser, and a
Liberty fixture must define the required rise/fall input, output, and slew
threshold percentages. For a Tcl control-flow change, prefer executing the
real legacy OpenROAD interpreter while stubbing only unrelated EDA commands;
this keeps the behavioral path dynamic without making parser compatibility an
unintended prerequisite.

## Required result matrix and resources

The local executor renders a case-owned prepared image and runs four fresh
host-networked Docker containers with `/workspace/openlane`, 8 CPUs, and 64 GiB:

| Stage | State | Script | Expected |
| --- | --- | --- | --- |
| `base_test` | base only | `test.sh` | intended failure |
| `base_regression` | base only | `regression.sh` | pass |
| `gold_test` | base + `gold.patch` | `test.sh` | pass |
| `gold_regression` | base + `gold.patch` | `regression.sh` | pass |

Persist all fields and statuses exactly as defined by the case-validation
contract, including non-empty target signatures and paths for all five logs.
Refer directly to that contract for the allowed status enums, failure stages,
script restrictions, and mechanical/independent-reverify acceptance rules.
