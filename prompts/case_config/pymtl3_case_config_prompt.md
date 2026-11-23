# PyMTL3 Case-Configuration Addendum

This addendum applies only to `pymtl/pymtl3`. The common Case-Configuration
prompt and `case-validation-contract.md` remain authoritative for artifact
ownership, status definitions, result fields, script restrictions, the four
fresh-container stages, and acceptance.

## Repository Profiles

Use exactly one existing profile and keep `/workspace/pymtl3` as the workdir.
The repository-level image names are shown for identification; the local
executor must render a case-owned prepared image from the selected profile.

- `legacy-py27-v4008` (`hwe-pymtl3-py27-v4008:v2`): Python 2.7, GCC 8,
  Verilator 4.008. Select this for candidate bases through the pre-Python-3
  epoch (the selected bases dated through 2019-06-19). These trees can use
  either `pymtl/` or the early `pymtl3/` package layout.
- `classic-py37-v4036` (`hwe-pymtl3-py37-v4036:v2`): Python 3.7, GCC 10,
  Verilator 4.036. This is the default for Python-3 candidate bases from
  2019-07 onward, including later `master`, course branches, and the 2025
  candidate, except for the four explicit branch bases below. Keep Python 3.7
  for bases before commit `c8a83ec9affd3678f58865835e631cd59fa0a2d3`:
  their AST construction predates Python 3.8's required `type_ignores` and
  changed `ast.arguments` shape.
- `parallel-py38-v4228` (`hwe-pymtl3-py38-v4228:v2`): Python 3.8,
  Verilator 4.228. Select only for bases
  `b13fe7b3c7c9f171b9535a9eb3b87d1a52e1fccd` and
  `3281937d968873aebf44ffbcd0c63ea75c03d4e1` (PRs 251 and 254).
- `assert-py38-v5016` (`hwe-pymtl3-py38-v5016:v2`): Python 3.8,
  Verilator 5.016. Select only for bases
  `c23a673c1a9fce8b4eff09c8c4833372eb7e6817` and
  `6da7397f212eafff9dab4505d53d9b18fff2465d` (PRs 260 and 262).

Every image also supplies Git history, C/C++/CFFI build tools, Graphviz,
Icarus Verilog, and Yosys. `VERILATOR_ROOT` is `/opt/verilator`, and
`PYMTL_VERILATOR_INCLUDE_DIR` is
`/opt/verilator/share/verilator/include`. The stable runtime terminal geometry
is `COLUMNS=120` and `LINES=40`; preserve those values when invoking scripts
so historical error formatting never observes a zero-width TTY. No candidate
requires submodules.

## Complete Case Preparation

The case-owned `prepare_script` must install the Python dependencies needed by
both scripts, install the checked-out tree, and leave all generated setup in
the prepared baseline. Do not put package installation or generated-code setup
in `test.sh` or `regression.sh`.

For `legacy-py27-v4008`, use Python-2-compatible pins such as:

```bash
python -m pip install --upgrade 'pip<21' 'setuptools<45' 'wheel<0.38'
python -m pip install \
  'pytest>=4.4,<5' 'hypothesis>=4.18,<5' 'pytest-xdist<2' \
  'cffi<1.16' 'greenlet<1' 'pyparsing<3' 'graphviz<0.17' 'attrs<20'
python -m pip install --no-deps -e .
```

For `classic-py37-v4036`, use a Python-3.7-compatible environment equivalent
to:

```bash
python -m pip install --upgrade 'pip<24.1' 'setuptools<69' 'wheel<0.43'
python -m pip install \
  'pytest>=6.2,<8' 'hypothesis>=5,<6.80' 'pytest-xdist<3' \
  'pytest-cov<5' 'cffi<2' 'greenlet<3' 'py<2' 'attrs<24' \
  'fasteners<1' graphviz
python -m pip install --no-deps -e .
```

For the Python-3.8 profiles, use an environment equivalent to:

```bash
python -m pip install --upgrade 'pip<25' 'setuptools<70' 'wheel<0.46'
python -m pip install \
  'pytest>=6.2,<8' 'hypothesis>=5,<6.100' 'pytest-xdist<3' \
  'pytest-cov<5' 'cffi<2' 'greenlet<3' 'py<2' 'attrs<24' \
  'fasteners<1' graphviz
python -m pip install --no-deps -e .
```

Use the smallest dependency set justified by the selected commit. Avoid
blindly installing the complete historical `requirements/CI.txt` or
`requirements/dev.txt`: they include release, formatting, coverage, and docs
packages that are unrelated to focused behavior and can pull incompatible
modern releases. Inspect `setup.py`, `requirements/release.txt`, and the
candidate's CI metadata at the selected base before finalizing pins.

## Dynamic Verification Routes

Prefer a focused self-contained pytest module created under `mktemp -d` by
each script. Set `PYTHONPATH=/workspace/pymtl3` when executing a temporary
module. Use the package/layout present at the selected base: early candidates
may import `pymtl`, while later candidates import `pymtl3`.

Useful routes include:

- Python elaboration and simulation for DSL, datatype, scheduling, tracing,
  interfaces, queues, memories, and standard-library behavior. Drive ports,
  tick the model, and assert observable values or traces.
- Verilog translation/import for backend behavior. Elaborate a small PyMTL
  model or an internally created Verilog placeholder, invoke the applicable
  translation/import pass, compile through Verilator, then drive and simulate
  the imported model. Translation text alone is insufficient when the repaired
  behavior concerns import or co-simulation.
- Yosys translation/import only when the patch specifically affects that
  backend. Keep the regression route small because full backend matrices are
  expensive and unnecessary.
- Parallel import cases may create multiple independent temporary pytest tests
  and run `python -m pytest -n 2 ...`; verify actual imported-model behavior
  and cache/isolation semantics, not merely that worker processes start.
- Assertion cases on the 5.016 profile should execute a Verilated design and
  observe assertion behavior through a subprocess when necessary, so a base
  abort cannot terminate the controlling test before it emits a target
  signature.

Both persisted scripts must create all temporary Python/Verilog stimulus
internally and clean it with a trap. Do not persist auxiliary test files.
Parseable `HWE_BENCH_RESULTS_START` / `TEST: ... PASS|FAIL` /
`HWE_BENCH_RESULTS_END` markers make signatures robust. The regression must
exercise related behavior but be distinct from the target test.

## Historical Traps

- The selected history changes from Python 2.7 to `python_requires >=3.6` in
  July 2019. Modern-only dependencies cannot be used in the legacy profile.
- Package paths change from `pymtl/` to `pymtl3/` before the Python transition;
  select imports and focused upstream test paths from the actual base tree.
- Pytest plugin APIs in these commits predate pytest 8. Pytest 7 may emit a
  `pytest_cmdline_preparse` deprecation warning; do not assert exact warning
  text unless the sourced PR makes it public behavior.
- Verilator APIs and generated makefile layouts are not interchangeable across
  4.008, 4.036, 4.228, and 5.016. Never substitute the host simulator.
- Base `b13fe7...` for PR 251 is internally caught between simulator epochs:
  4.036 lacks `VerilatedContext`, while its 4.228 CI choice exposes thread
  sources the base importer compiles without the later support. If the gold
  patch does not repair the exact dynamic route, record an evidence-backed
  `task_quality_issue`; do not call this a repository-template failure and do
  not modify source in `prepare_script` to conceal it.
- Verilator import creates C++ sources, objects, shared libraries, and cache
  files in the current directory. Create these only during validation in the
  fresh container; do not make preparation decide pass/fail.
- A nonzero backend compile is `error` unless that precise compile behavior is
  the targeted, gold-repaired signal. Choose a semantic runtime signature when
  possible.

## Required Validation

Use the local executor once with the selected profile and a case-owned image.
It must build the complete `prepare_script` into that image and run
`base_test`, `base_regression`, `gold_test`, and `gold_regression` in four fresh
local Docker containers with host networking, 8 CPUs, 64 GiB, and
`/workspace/pymtl3` as the workdir.

The required matrix remains base test fail with the intended signature, base
regression pass, gold test pass with the intended signature, and gold
regression pass. Use the status definitions and failure-stage enums directly
from `case-validation-contract.md`; do not weaken `success` or reinterpret an
unrelated exception as the intended base failure.
