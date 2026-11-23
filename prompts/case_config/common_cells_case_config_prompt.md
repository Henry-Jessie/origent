# `pulp-platform/common_cells` Case-Configuration Addendum

The common Case contract remains authoritative. This addendum only records
repository-specific profile selection and verification guidance for
`pulp-platform/common_cells`.

## Repository profile

Select the existing `bender-v032-verilator` profile for every candidate in the
supplied repository set.

- Repository-level image: `hwe-common-cells-bender-v032-verilator:v2`
- Workdir: `/workspace/common_cells`
- Base OS: Ubuntu 24.04
- Pinned dependency manager: Bender 0.32.1
- Available open-source tools: Verilator 5.032, Icarus Verilog 12.0, Yosys
  0.33, Z3 4.8.12, GCC/G++ 13.3, Make, and Python 3.12

The 40 selected candidates span October 2018 through April 2026. Their 36
unique base commits all retain `Bender.yml`; dependency versions change over
time, but no candidate uses a repository submodule or requires a separate
durable compiler epoch. The profile includes explicit fetch support for the
otherwise-unreachable candidate bases associated with PRs #235 and #293.

## Preparation

Write a complete case-owned `prepare_script`. The usual starting point is:

```bash
#!/usr/bin/env bash
set -euo pipefail

bender checkout
bender packages >/tmp/common_cells-bender-packages.txt
test -s /tmp/common_cells-bender-packages.txt
```

Add only preparation required by the selected commit and chosen dynamic test.
Do not check out or reset a commit, inspect or apply `gold.patch`, or decide the
case outcome in this script. There are no repository submodules to initialize.

The prepared-image renderer runs this script after checking out `base_sha`, then
snapshots the prepared tree. Use the case-owned prepared image and executor
paths supplied under `Current Case`; do not reuse the repository-level image as
the final prepared image.

## Build and verification routes

The durable build metadata comprises `Bender.yml`, `src_files.yml`, historical
`common_cells.core`, a small top-level `Makefile`, and later `formal/*.sby`
targets. Candidate patches commonly touch one or a few parameterized
SystemVerilog cells, so a focused self-checking testbench is usually the most
credible and proportional route.

Prefer Verilator for synthesizable and timed SystemVerilog tests. A typical
self-contained script creates its testbench under `mktemp -d`, removes it with
a trap, compiles only the DUT and its actual dependencies, then executes the
generated binary:

```bash
probe_dir="$(mktemp -d)"
trap 'rm -rf "$probe_dir"' EXIT

# Create "$probe_dir/tb.sv" inside this script.
verilator --binary --timing --assert -Wno-fatal \
  --top-module tb --Mdir "$probe_dir/obj" \
  -Iinclude "$probe_dir/tb.sv" <ordered-focused-source-list>
"$probe_dir/obj/Vtb"
```

Use `bender script flist-plus` with the commit-appropriate targets when a cell
has package, macro, or external `tech_cells_generic` dependencies. Inspect the
result to determine the correct order and include directories, but keep the
executed compile list focused. When only simple language features are needed,
Icarus (`iverilog -g2012` followed by `vvp`) is also available. Yosys can support
focused synthesis or formal checks where simulation is not the right signal.

Useful target combinations include `-t simulation -t verilator` and, when the
manifest defines it, `-t test`. Targets and filenames changed over history, so
derive them from the selected `base_sha`; do not assume the current default
branch layout.

## Historical traps

- `test/simulate.sh` is primarily a Questa/ModelSim (`vsim`) regression and
  `test/synth.sh` expects Synopsys Design Compiler. Those commercial tools are
  not in the profile. Do not report their absence as a template failure when a
  focused open-source dynamic check is feasible.
- Whole-repository Verilator lint is not a stable cross-history regression.
  Older Bender dependency lists include analog gate primitives unsupported by
  Verilator, while other broad lists include sources or assertions intended for
  commercial simulators. Compile the target cell and only its real dependencies.
- Module names, package names, testbench names, and the `cc_` prefix change in
  recent history. Read the exact base tree with `git show`, `git grep`, and
  `git ls-tree` before writing scripts.
- The register/assertion macro headers live under `include/common_cells` in
  applicable eras. Pass `-Iinclude` and any Bender-emitted defines needed by the
  focused target. Disabling unrelated repository assertions may be reasonable
  for a narrow behavioral test, but never disable the assertion that is itself
  the intended signal.
- Parameter edge cases can be tool-sensitive. In Stage A, the pre-fix PR #188
  width-one popcount already behaved correctly under Verilator 5.020, and the
  pre-fix PR #57 width-one LZC produced an elaboration error rather than a valid
  behavioral failure. Confirm that the base truly lacks the target behavior;
  use `task_quality_issue` when it already passes, and treat unrelated compile
  failures as errors rather than the desired fail signal.
- The initial readiness image used Ubuntu's Verilator 5.020. PR #163's valid
  gold behavior produced no clock edges there but passed under Verilator 5.032,
  so the durable v2 profile SHA-pins and builds 5.032 for all candidates.
- Some feature patches add a new module or deliberately change its public
  interface. A missing-module or port-mismatch compile error is not by itself a
  dynamic behavioral test. Prefer a runtime-observable route; if none can
  satisfy the contract, classify the case honestly.
- Tests in the sourced candidate rows are often absent or written for commercial
  simulators. This does not justify static source inspection as the PASS/FAIL
  signal. Create a small executable simulation, synthesis, or formal check.

## Test-script requirements

Persist exactly one complete `prepare_script`, `test.sh`, and `regression.sh`.
Both test scripts must start with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

Each test script must create all temporary benches, C++ harnesses, file lists,
or stimulus internally and must clean them before exit. Do not persist auxiliary
test files. Use the same test bytes for base and gold. Do not read source text,
Git state, task metadata, or `gold.patch` to decide the result.

`test.sh` must dynamically expose the behavior changed by the patch, with an
exact and credible target-failure signature on the base and a target-pass
signature on gold. `regression.sh` must exercise a meaningful related invariant
and cannot be a duplicate or no-op. Keep both focused once they demonstrate the
required behavior.

Emit parseable markers when practical:

```text
HWE_BENCH_RESULTS_START
TEST: <name> ... PASS|FAIL
HWE_BENCH_RESULTS_END
```

## Required validation

Run the supplied local executor once. It owns checkout, prepared-image
rendering, image construction, patch application, and the four required fresh
containers:

1. `base_test`: base plus `test.sh` must fail with the intended signature.
2. `base_regression`: base plus `regression.sh` must pass.
3. `gold_test`: gold-patched tree plus the same `test.sh` must pass.
4. `gold_regression`: gold-patched tree plus the same `regression.sh` must pass.

The prepared runtime is local Docker. Every validation container must use host
networking, the template workdir, 8 CPUs, and 64 GiB memory; the supplied
executor enforces these resources. Inspect the executor JSON and all stage logs.
Generation or compilation alone is not acceptance.

Use the exact status definitions and result schema in
`skills/repo-template/references/case-validation-contract.md`.
In particular, use `success` only for the complete accepted matrix;
`task_quality_issue`, `uncreatable`, and `repo_template_needs_update` retain
their contract meanings and must be supported by concrete evidence.
