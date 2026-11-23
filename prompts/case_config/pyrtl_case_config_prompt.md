# UCSBarchlab/PyRTL Case-Configuration Addendum

This addendum supplements `prompts/case_config/common_case_config_prompt.md` for
exactly one `UCSBarchlab/PyRTL` case. The case-validation contract remains
authoritative for artifact ownership, script rules, result fields and enums,
status meanings, and acceptance.

## Repository Profiles

Use the existing template import path:

```text
harness.repos.python.pyrtl:template
```

The workdir is `/workspace/pyrtl`. Select exactly one of these profiles from the
base commit's tree:

- `legacy-py39-setuptools` uses repository image
  `hwe-pyrtl-legacy-py39:v1`. Select it when `uv.lock` is absent. It covers the
  2018-2025 candidate history, including `setup.py`/tox/nose, later
  `setup.py`/tox/pytest, and pre-uv `pyproject.toml`/Hatch layouts. Python 3.9 is
  intentional: early PyRTL source subclasses aliases such as
  `collections.Mapping` that were removed in Python 3.10.
- `modern-py311-uv` uses repository image `hwe-pyrtl-modern-py311:v1`. Select it
  only when the base tree contains `uv.lock` and `justfile`. This is the
  post-2025-11 uv epoch. The image fixes uv to the installed Python 3.11 runtime
  (`UV_PYTHON=3.11`, `UV_PYTHON_DOWNLOADS=never`) even when `.python-version`
  names a newer interpreter.

The candidate history used to establish this boundary spans 2018-04-11 through
2026-04-23. Do not select a profile merely from the PR date; inspect the base
tree with `git cat-file -e <base_sha>:uv.lock` or `git ls-tree`.

## Available Repository Tooling

Both images include Git, Python/pip, GCC/G++, Clang, Make, patch/diff utilities,
Graphviz, Icarus Verilog, and Yosys. Python packages available at repository
level include setuptools/wheel, Hatch/Hatch-VCS, `editables`, pytest,
pytest-cov, pytest-xdist, pyparsing, six, and the Graphviz binding. The modern
profile also includes uv.

PyRTL's useful dynamic entry points include:

- `pyrtl.Simulation`, `pyrtl.FastSimulation`, and
  `pyrtl.CompiledSimulation` (the latter invokes Clang in old commits);
- self-contained Python programs that build a block, drive one or more steps,
  and inspect named outputs, registers, traces, or memories;
- focused unittest/pytest methods when they already exist in the selected base;
- BLIF import and Verilog export through historical `pyrtl/inputoutput.py` or
  later `pyrtl/importexport.py` APIs;
- Yosys-backed area/delay or synthesis flows and Graphviz rendering when the
  repaired behavior actually concerns those integrations.

Prefer a short Python stimulus created inside `test.sh` over a broad suite. A
strong target test constructs the smallest relevant PyRTL block, performs real
simulation/compilation/import/export/transformation work, and checks the
observable result. A regression should exercise a related invariant through a
separate stimulus or simulation route.

## Complete Case-Owned Preparation

`prepare_script.sh` must be complete and must use the required strict Bash
preamble. It runs after the renderer checks out the base commit. Do not reset or
switch commits, apply the gold patch, or move dependency installation into
`test.sh` or `regression.sh`.

For a legacy-profile case, the normal preparation is:

```bash
python -m pip install --no-build-isolation -e .
python -c 'import pyrtl; print(pyrtl.__file__)'
```

This works for both setuptools and the pre-uv Hatch layout because the image
already carries the durable build backends and editable-install helper. Add
commit-specific setup only when inspection demonstrates that it is required.
Do not blindly install an old full `requirements.txt`: early files pin obsolete
lint/documentation packages that are unrelated to a focused behavioral case.

For a modern-profile case, use:

```bash
uv sync --frozen --python 3.11
uv run --python 3.11 python -c 'import pyrtl; print(pyrtl.__file__)'
```

Run modern tests through `uv run --python 3.11 ...`. Do not let
`.python-version` trigger an interpreter download.

## Historical Traps and Test Guidance

- PyRTL renamed its import/export implementation from `inputoutput.py` to
  `importexport.py`. Resolve APIs from the selected base rather than assuming
  the recent filename.
- The suite used nose in early history and migrated to pytest in 2023. Recent
  pytest can execute many unittest-style tests, but a self-contained Python
  stimulus is often more stable and proportional.
- Early code emits Python 3.9 `SyntaxWarning`s and uses deprecated collection
  aliases. Do not mistake warnings for the target failure.
- Old compiled simulation calls `clang` and creates transient shared objects.
  Let PyRTL own those temporary files; do not persist generated artifacts.
- Pre-uv Hatch commits derive versions from Git. The repository image provides
  a stable pretend version, so avoid replacing the prepared snapshot's Git
  metadata.
- Many repaired behaviors are observable through named wires. Explicitly name
  registers, inputs, and outputs because early `SimulationTrace` rejects a
  design with no named traceable wire.
- BLIF cases generally need pyparsing, and Yosys/Graphviz routes should be used
  only when they materially verify the target behavior.
- Do not use source-text, diff, or metadata inspection as the PASS/FAIL signal.
  The final scripts must dynamically compile, simulate, transform, import,
  export, or otherwise execute the target behavior.

Both `test.sh` and `regression.sh` must be self-contained, create any temporary
stimulus internally, and emit distinct parseable markers. Catch an exception
only when the exception category and trigger are the public behavior; do not
require incidental exact diagnostic text. Keep the regression meaningful and
related, but separate from the fail-to-pass assertion.

## Required Local Validation

Use the case-owned prepared image and build-context paths supplied under
`Current Case`. The local executor must render metadata with the selected
profile and complete case-owned preparation, then run these four stages in four
fresh containers:

| Stage | Patch state | Script | Required result |
|---|---|---|---|
| `base_test` | base | `test.sh` | intended target failure |
| `base_regression` | base | `regression.sh` | pass |
| `gold_test` | gold applied | `test.sh` | pass |
| `gold_regression` | gold applied | `regression.sh` | pass |

Every container must use host networking, `/workspace/pyrtl`, 8 CPUs, and 64
GiB memory. A generation-only or reused-container result is not acceptance.
Inspect all executor logs and copy their results into the complete
contract-shaped `result.json`.

Use the status definitions exactly as documented in
`skills/repo-template/references/case-validation-contract.md`.
In particular, report a demonstrated missing durable repository capability as
`repo_template_needs_update`; use `task_quality_issue` for a sourced PR that
cannot produce the required behavioral matrix; and reserve `uncreatable` for
external infrastructure that prevents reliable validation.
