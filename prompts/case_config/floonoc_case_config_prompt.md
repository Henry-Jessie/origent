# FlooNoC Case-Configuration Addendum

This addendum supplements `prompts/case_config/common_case_config_prompt.md` for
`pulp-platform/FlooNoC`. The common prompt and
`skills/repo-template/references/case-validation-contract.md` remain
authoritative. In particular, use the status meanings in the contract's
`Result and Status Enums` section without redefining them here.

## Repository Profile

Use the existing profile explicitly:

```text
profile: unified-py312-bender032
repository image: hwe-floonoc-py312-bender032:v1
workdir: /workspace/floonoc
runtime: local_docker
```

This single profile covers all selected 2023-2026 bases. It provides Ubuntu
24.04, Python 3.12, `uv` 0.8.22, Bender 0.32.1, Icarus Verilog 12, Verilator
5.020, GCC/G++, Clang, Make, CMake, and Ninja. All selected packaged FlooGen
trees require Python 3.10 or newer, and Bender 0.32.1 successfully consumes both
the old and recent lock/manifest layouts. Do not invent another profile.

The base image contains a full repository clone plus two candidate base objects
that are fetchable by SHA but no longer retained by a named remote branch. No
selected base uses Git submodules. FlooNoC's `pd/` entry in newer Bender
manifests is a tracked path dependency, not a reason to initialize submodules.

## Historical Layouts and Preparation

Detect files at the selected base commit rather than assuming the current tree:

- Early trees use `src/`, `test/`, and `requirements.txt`; their generator is
  under `util/` and their primary Make targets call Questa.
- Later trees use `hw/`, `hw/tb/`, `floogen/`, and a setuptools-based
  `pyproject.toml`.
- Bases from late 2025 onward add `uv.lock`/`uv_build`; some also contain a
  `.python-version` naming Python 3.14. Use the profile's Python 3.12 explicitly,
  which satisfies `requires-python >=3.10`; do not let `uv` download another
  interpreter.

The complete case-owned `prepare_script` should normally create a repository
virtual environment, install the commit's Python dependencies when present, and
checkout Bender dependencies. A proven adaptive pattern is:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
if test -f uv.lock; then
  UV_PROJECT_ENVIRONMENT="$PWD/.venv" \
    uv sync --locked --python "$PWD/.venv/bin/python"
elif test -f pyproject.toml; then
  python -m pip install -e .
elif test -f requirements.txt; then
  python -m pip install -r requirements.txt
fi
bender checkout
```

Adapt this only when the selected commit and intended dynamic test provide
evidence that less or more is needed. Keep all dependency installation,
configuration, and generated-code setup in `prepare_script`, never in
`test.sh` or `regression.sh`. The script must not checkout/reset commits or read
or apply the gold patch.

## Useful Dynamic Verification Routes

Prefer the smallest route that observes the repaired behavior:

- FlooGen behavior: execute the installed Python package or CLI, construct a
  temporary YAML/configuration or model input, and assert the generated model or
  generated SystemVerilog behavior. `python -m pytest` is useful for a focused
  existing test, but the target script must distinguish the repaired behavior.
- Focused RTL: create a temporary self-checking SystemVerilog testbench inside
  the script and compile/run it with `verilator --binary --timing --top-module
  <top> --Mdir <temporary-directory> ...`. Select only the DUT and required
  package/dependency sources.
- Dependency discovery: `bender script flist -t <target>` produces a plain file
  list. `bender script verilator ...` produces a Verilator response file; invoke
  it with `verilator -f <response-file>`. It is not a shell script.
- Repository regressions: a focused FlooGen pytest subset, a second related
  generated configuration, or a separate small RTL invariant is appropriate.

Create every temporary testbench, response file, generated configuration, and
output directory within the executing script (normally beneath `mktemp -d`) and
remove it with a trap. Persist exactly `test.sh` and `regression.sh`.

## Known Traps

- The Makefile's main simulator targets require proprietary Questa or VCS,
  which are not installed. Do not report their absence as the intended failure.
- Broad Bender `test` targets pull dependency benches containing constrained
  randomization, SVA sequence delays, and deprecated switch primitives that
  Verilator 5.020 does not support. Narrow the source/target set; use
  `--no-default-target` when the implicit target set is not appropriate.
- Icarus does not support enough of the parameterized-type SystemVerilog used by
  the full design. It remains useful for simple isolated modules; otherwise use
  Verilator.
- The repository changes from `src/test` to `hw/hw/tb`; never hard-code one
  layout before inspecting the base.
- Bender's checked-out dependencies live under `.bender/`. Obtain their exact
  paths from Bender output rather than guessing checkout hashes.
- Some old unpinned Python dependencies emit warnings with current packages.
  Warnings alone are not target failures. An unrelated import, compilation, or
  elaboration failure is `error`, not the required base `fail`.
- Generated SystemVerilog is valid dynamic output and may be parsed or compiled
  by a test. Reading repository source text or diffs to decide pass/fail is not.

## Required Validation Shape

Both scripts must start with `#!/usr/bin/env bash` and `set -euo pipefail`, be
self-contained, use exit status as the primary signal, and preferably emit
`HWE_BENCH_RESULTS_START`/`HWE_BENCH_RESULTS_END` markers. Use one exact target
failure signature and one exact target pass signature.

The local executor must build the case-owned prepared image and run the same
script bytes in four fresh containers:

| Stage | State | Script | Required outcome |
|---|---|---|---|
| `base_test` | prepared base | `test.sh` | intended target failure |
| `base_regression` | prepared base | `regression.sh` | pass |
| `gold_test` | prepared base plus gold patch | `test.sh` | pass |
| `gold_regression` | prepared base plus gold patch | `regression.sh` | pass |

Each container must use local Docker, host networking, `/workspace/floonoc`, 8
CPUs, and 64 GiB memory. The prepared image name must be the case-owned name
provided under `Current Case`. Do not claim success unless the local executor's
result is accepted and all four outcomes have the required values.
