# LiteDRAM Case-Configuration Addendum

This addendum applies only to `enjoy-digital/litedram`. Follow the common Case
prompt and `skills/repo-template/references/case-validation-contract.md`
for authoritative artifact ownership, result fields, status definitions, and
acceptance rules.

## Repository Profile

Select the existing `py310-hdl` profile for every supplied LiteDRAM candidate.
It renders from `harness.repos.python.litedram:template` with:

```text
repository image: hwe-litedram-py310-hdl:v1
base image:       python:3.10-bookworm
workdir:          /workspace/litedram
```

The selected history has 46 candidates and 44 unique base commits from 2018
through 2025. Every base uses `setup.py`; declared Python requirements range
from Python 3.5+ through `~=3.7`, so Python 3.10 covers the history. No selected
base contains a submodule. The profile includes Git, native build tools, Meson,
Ninja, Icarus Verilog, Verilator, GHDL, and `riscv64-unknown-elf-gcc`.
LiteX/Migen dependency alignment remains case-owned because the repository has
no dependency lock and those projects changed independently of LiteDRAM.

## Complete Preparation

Write a complete `prepare_script` for the selected base. A useful starting
point for many candidates is:

```bash
python -m pip install --upgrade 'pip<26' 'setuptools<76' wheel
python -m pip install migen litex
python -m pip install -e .
```

The repository image already has `pytest`, PyYAML, Requests, Pexpect, Meson,
and Ninja. Do not assume that installing LiteDRAM itself supplies Migen or LiteX
for old commits: pre-2025 `setup.py` files commonly omit those dependencies.
Stage A verified Migen 0.9.2 and the PyPI LiteX 2024.12 package with focused
2018, 2020, and 2025 candidates, but each case must still validate the APIs its
test actually imports.

Install any additional Python package, matching dependency revision, or
generated-code setup in `prepare_script`, never in `test.sh` or
`regression.sh`. Historical tests that import `litex.boards.*` predate the
split to `litex_boards.*`; a missing boards module is dependency-version
evidence, not the intended fail-to-pass signal. Install a compatible boards
package or use a focused route that does not require board targets. Do not run
`python setup.py test` merely as a compatibility fallback: setuptools test
support and test discovery changed across this history.

## Verification Routes

Prefer a focused dynamic route tied to the repaired behavior:

- Migen simulations through `migen.run_simulation` or helpers in `test/common.py`;
- one targeted `unittest` or `pytest` method when that test exists on the base;
- a self-contained Migen module/testbench embedded in the persisted script;
- elaboration or HDL conversion followed by a semantic assertion when the
  repaired behavior is construction or generated hardware structure;
- LiteX/Verilator simulation only when the behavior actually requires the
  generated SoC or simulator path;
- direct execution of module timing, SPD parsing, initialization-header, or
  configuration-generation APIs for software-observable behavior.

Useful command shapes include:

```bash
python -m unittest -q test.test_timing.TestTiming.test_txxd_controller
python -m pytest -q test/test_fifo.py::TestFIFO::test_fifo_continuous_stream_short_with_bypass
python -m test.run_benchmarks test/benchmarks.yml --timeout 540
python3 .sim-test.py --sdram-module=MT41J128M16
```

Broad benchmarks and full LiteX simulation are not required when a smaller
simulation or API execution proves the target behavior. Keep both scripts
within the contract's 1,200-second limit.

## Historical Traps

- Early trees use `README` and `python setup.py test`; later trees use
  `README.md`, GitHub Actions, and eventually `python -m pytest`.
- LiteDRAM does not pin Migen or LiteX. Current PyPI dependencies often work for
  focused old tests, but old board/example suites may require contemporary
  dependencies or the separate `litex-boards` project.
- Some PR patches add their own test module, CSV stimulus, or helper. The same
  `test.sh` bytes must run on base and gold, so embed the minimum stimulus and
  testbench in the script instead of importing a file that exists only after
  applying `gold.patch`.
- When a script materializes Python code below `/tmp`, run it with
  `PYTHONPATH=/workspace/litedram` (or insert that repository root into
  `sys.path`) before importing the repository's `test` package. Python sets
  `sys.path[0]` to the temporary file's directory; relying only on the
  container workdir causes `ModuleNotFoundError` before the dynamic test runs.
- Several hardware-facing files contain Xilinx or Lattice primitives. Prefer
  Migen simulation around portable control/data logic unless vendor primitive
  behavior is itself the target.
- Verilator-based `.sim-test.py` also builds a LiteX BIOS and can need the
  RISC-V compiler and compatible LiteX ecosystem packages. Treat unrelated
  SoC build failures as errors, not an intended base failure.
- Migen simulations can signal the target through an assertion or a bounded
  timeout. Only classify a timeout as the intended `fail` when the targeted
  protocol behavior is demonstrably stuck; generic hangs remain errors.
- `git apply` may report historical trailing whitespace. Patch application is
  owned by the local executor; the test scripts must not apply or inspect the
  patch.

## Script and Result Discipline

Both persisted scripts must start with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

Create all temporary stimuli internally, exercise observable behavior, and
emit a narrow parseable marker when practical. `test.sh` must fail on the base
with the intended signature and pass on gold. `regression.sh` must cover a
meaningful related invariant and pass on both states; it cannot duplicate the
target test or merely import the package.

The local executor must render a case-owned prepared image from the complete
`prepare_script`, verify its metadata, and run this exact matrix in four fresh
containers:

| Stage | State | Script | Expected |
|---|---|---|---|
| `base_test` | base | `test.sh` | intended fail |
| `base_regression` | base | `regression.sh` | pass |
| `gold_test` | gold patch applied | `test.sh` | pass |
| `gold_regression` | gold patch applied | `regression.sh` | pass |

Every container must use local Docker, host networking, `/workspace/litedram`,
8 CPUs, and 64 GiB memory. Copy all outcomes and log paths from the executor;
use `success` only when it reports acceptance. Use the status definitions in
`skills/repo-template/references/case-validation-contract.md`
without weakening or redefining them.
