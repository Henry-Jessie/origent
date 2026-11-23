# VUnit/vunit Case-Configuration Addendum

Use the common HWE Case Validation Contract as the authority for script
ownership, result fields and enums, status meanings, and acceptance. This
addendum provides repository-specific guidance for `VUnit/vunit` only.

## Profile and Runtime

Select the existing profile `py310-ghdl6` for every candidate in this
repository.

- Repository-level image: `hwe-vunit-py310-ghdl6:v1`
- Workdir: `/workspace/vunit`
- Prepared runtime: local Docker with host networking, 8 CPUs, and 64 GiB
- Durable tools: Python 3.10.18, GHDL 6.0.0 mcode, Icarus Verilog 12.0,
  Verilator 5.020, GCC/G++, Make, and standard patch/archive utilities

Python 3.10 is intentional: it retains `inspect.getargspec` for the oldest
selected VUnit trees while satisfying the recent package requirement of
Python 3.10 or newer. The image's `ghdl` command is a compatibility wrapper
for historical VUnit/GHDL interactions; use the normal command from `PATH`
and do not invoke `/opt/ghdl/bin/ghdl` directly.

## Complete Case Preparation

The case-owned `prepare_script` replaces the profile default and therefore
must perform all required preparation itself. Normally it should:

1. Report `python --version` and `ghdl --version` for the preparation log.
2. If there is no `pyproject.toml`, install `pip<22` and
   `setuptools==44.1.1`. The legacy `setup.py` metadata uses a license list,
   and the older pip/setuptools pair preserves the `setup.py develop`
   editable-install path that accepts it on Python 3.10.
3. If `pyproject.toml` expresses `license` as a string, install
   `setuptools>=77,<82` before the editable install. This supports the recent
   SPDX/PEP 621 metadata while avoiding unbounded backend drift.
4. Otherwise, if `pyproject.toml` mentions `setuptools_scm`, install
   `setuptools_scm<3`; historical metadata relies on that API.
5. Run `python -m pip install --no-build-isolation -e .` and verify that
   `import vunit` resolves from the worktree.

Do not put dependency installation in `test.sh` or `regression.sh`. Do not
initialize all submodules by default. Some cases involving OSVVM or
JSON-for-VHDL need their corresponding gitlink; initialize only the required
path recursively in `prepare_script`. Ordinary Python parser, core VHDL,
verification-component, and example tests do not need those submodules.

## Historical Layouts and Entry Points

The repository is a Python package that orchestrates HDL compilation and
simulation. Candidate history spans legacy `setup.py`, transitional
`pyproject.toml`/`setuptools_scm`, and modern PEP 621 metadata. Python unit
tests moved from `vunit/test/unit/` to `tests/unit/`; inspect the selected
commit before choosing a path.

Useful focused dynamic routes include:

- `python -m pytest -q <existing-unit-test-path>` for parser, preprocessing,
  scheduling, UI, and simulator-interface behavior.
- `python vunit/vhdl/<library>/run.py '<exact test filter>'` for core VHDL
  library behavior such as logging, data types, run control, or checks.
- `python vunit/vhdl/verification_components/run.py '<exact test filter>'`
  for AXI, Avalon, Wishbone, UART, stream, memory, and synchronization VCs.
- `python examples/vhdl/run/run.py lib.tb_minimal.all` for a small independent
  VHDL/GHDL regression when it is meaningfully related to the target.
- Repository run scripts with `--list` to confirm exact test names before a
  focused execution.

Prefer the narrowest real dynamic route. A parser or orchestration change can
be tested through an inline Python program importing the installed package. A
VHDL API or verification-component change normally deserves an inline
temporary VHDL testbench plus a temporary Python VUnit runner, both created by
the persisted shell script and removed automatically with its temporary
directory. Use `VUNIT_SIMULATOR=ghdl` when simulator choice might otherwise be
ambiguous.

## Test Construction Traps

- `test.sh` and `regression.sh` must each create any auxiliary Python, VHDL,
  Verilog, configuration, stimulus, or output directory at runtime. Persist
  only those two shell scripts.
- Do not use the mere presence of an upstream newly added test as the base
  failure: selecting a test name absent on the base often produces a no-tests
  error rather than the target behavior. Reproduce the public behavior with a
  self-contained probe.
- A compile or elaboration error is not an intended base failure unless the
  repaired behavior is specifically language acceptance. Otherwise require a
  simulation, parser, or software assertion that identifies the target bug.
- Historical VHDL sources can emit warnings under GHDL 6. Do not match warning
  wording as the signal. Use exit status plus a semantic marker emitted by the
  dynamic probe.
- Avoid broad VUnit suites: many intentionally contain failing or stalling
  examples. Always apply an exact test filter and keep each script below the
  contract's 1,200-second limit.
- VUnit output directories cache compiled libraries. Since every contract
  stage runs in a fresh container, create a case-local temporary output path
  inside each script and do not rely on files from another stage.
- Do not bypass the installed editable package with an unrelated PyPI VUnit
  release. Ensure imports resolve to `/workspace/vunit`.

## Required Evidence

Choose an exact target-failure signature emitted only after the intended base
assertion is observed, and an exact target-pass signature emitted after the
same dynamic behavior succeeds with `gold.patch`. The regression must exercise
meaningful related behavior and must pass on both patch states.

The local executor must produce the four-stage matrix defined by
`skills/repo-template/references/case-validation-contract.md`:
base test fails with the intended signal, base regression passes, gold test
passes, and gold regression passes. Use the contract's definitions directly
for `success`, `task_quality_issue`, `uncreatable`, and
`repo_template_needs_update`; do not weaken or redefine them here.
