# chipsalliance/i3c-core Case-Configuration Guidance

Use the repository profile `py311-verilator-v5` for every candidate in this
repository. Its repository-level image is
`hwe-i3c-core-py311-verilator-v5:v1`, and its workdir is
`/workspace/i3c-core`. The image provides Python 3.11, uv, GCC/G++, Make,
Verilator 5.024, and Icarus Verilog 12.0. Candidate history and direct probes
show that this one profile covers both the legacy requirements-only tree and
the newer uv-workspace tree.

## Preparation

Supply a complete case-owned `prepare_script`. The prepared-image renderer
starts from the repository-level image, checks out the candidate base commit,
and initializes the two repository submodules required by the Python/Cocotb
flow:

- `third_party/caliptra-rtl`
- `third_party/cocotbext-i3c`

Do not recursively initialize unrelated submodules in the case script. Do not
assume Python packages from an exploratory or default prepared image are
present. The stable preparation route across the admitted history is:

```bash
set -euo pipefail
cd /workspace/i3c-core
test -f requirements.txt
test -f verification/cocotb/noxfile.py
test -d third_party/caliptra-rtl/src
test -f third_party/cocotbext-i3c/pyproject.toml
python -m pip install --upgrade 'pip<26' setuptools wheel
python -m pip install -r requirements.txt
cocotb-config --version
verilator --version
```

Older commits have only the pinned `requirements.txt`-style environment.
Newer commits also contain `pyproject.toml`, `uv.lock`, and a uv workspace, but
retain a Python-3.11-compatible `requirements.txt` that includes the local
packages and Git-pinned Cocotb dependencies. Prefer the commit's own
`requirements.txt`; do not copy dependency pins from another epoch. If a case
chooses `uv sync`, it must explicitly arrange the resulting virtualenv on
`PATH` for every later script, so the direct pip route is usually less fragile.

## Dynamic verification routes

The main open-source verification route is Make + Cocotb + Verilator under
`verification/cocotb`. The nox file documents the groups and tests, but direct
Make targets are often the clearest self-contained case commands:

```bash
cd /workspace/i3c-core/verification/cocotb
make -C block/recovery_pec all \
  MODULE=test_pec COCOTB_RESULTS_FILE=hwe-recovery-pec.xml SIM=verilator

make -C block/width_converter_Nto8 all \
  MODULE=test_converter COCOTB_RESULTS_FILE=hwe-width.xml SIM=verilator

make -C top/i3c_axi all \
  MODULE=test_i3c_target TESTCASE=<focused_cocotb_test> \
  COCOTB_RESULTS_FILE=hwe-focused.xml SIM=verilator
```

Other useful groups include `block/bus_rx_flow`, `block/bus_tx_flow`,
`block/ccc`, `block/ctrl_bus_monitor`, `top/i3c_ahb`, and `top/i3c_axi`.
Select the smallest group that dynamically exercises the changed RTL. Use a
top-level AXI or AHB target when the behavior crosses CSRs, descriptors,
recovery, CCC handling, or I3C bus transactions; use a block target for a
genuinely local data-path or FSM behavior.

Make targets commonly run `make config` and regenerate CSR/configuration
collateral before compiling. Allow those generated changes in the ephemeral
test container, but do not treat text generation or Verilator compilation by
itself as a behavioral test. Verilator emits many non-fatal warnings in
top-level builds; do not mistake known warnings for a test failure.

Recent nox sessions may create isolated virtualenvs while their dependency
install call is disabled, even though the commit's packages were installed
globally. Use direct Make as above, or deliberately configure nox to use the
prepared interpreter. Do not assume a nox-created environment inherits the
prepared dependencies.

Some Cocotb/Make versions can return a zero Make status even when Cocotb records
a failed assertion. Each script must therefore inspect the produced JUnit XML
or equivalently require the Cocotb summary to report `FAIL=0`; command exit
status alone is insufficient. Give every invocation its own explicit
`COCOTB_RESULTS_FILE`.

## Case-owned scripts

Write self-contained executable `test.sh` and `regression.sh`. Each script is
run in a fresh container and must perform all of its own configuration,
generation, compilation, simulation, result-file cleanup, and result checking.
Never rely on `.nox`, `sim_build`, generated CSR files, XML, environment changes,
or caches produced by another stage.

The focused test must be prosecutor-grade: it should fail for the candidate's
specific behavioral defect on the base tree and pass after the gold patch. A
new focused Cocotb test may be added by `test.sh`; prefer a case-owned test file
or a narrowly scoped edit that is idempotent in a fresh tree. Do not implement
or approximate the gold RTL in the test. Do not merely grep source text.

The regression must be a bounded pre-existing dynamic Cocotb test, distinct
from the prosecutor test and credible for the changed area. Keep it small
enough to run independently four times during generation/reverification.
Top-level compilation is feasible with the required resources, but a local
block regression is preferable when it still covers a relevant unaffected
path.

The required matrix is:

- base tree + `test.sh`: fail for the intended behavioral reason;
- base tree + `regression.sh`: pass;
- gold-patched tree + `test.sh`: pass;
- gold-patched tree + `regression.sh`: pass.

All four executions must use fresh local Docker containers with host networking,
8 CPUs, 64 GiB memory, the recorded prepared image, and
`/workspace/i3c-core` as workdir. The case owns its complete preparation,
prepared image, scripts, and result evidence.

Use the authoritative status definitions and schema from
`skills/repo-template/references/case-validation-contract.md`.
Do not redefine, weaken, or infer alternate meanings for `success`,
`task_quality_issue`, `uncreatable`, or `repo_template_needs_update`.
