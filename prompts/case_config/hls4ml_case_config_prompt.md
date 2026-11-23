# hls4ml Case-Configuration Addendum

This addendum is repository-specific guidance for `fastmachinelearning/hls4ml`.
The status definitions, artifact ownership, script restrictions, four-stage matrix,
result schema, and acceptance rules in
`skills/repo-template/references/case-validation-contract.md` are
authoritative.

## Profiles and selection

The repository workdir is `/workspace/hls4ml`. Select from these existing profiles
by inspecting the supplied base tree, not merely the PR date:

- `legacy-py27-scripts` (`hwe-hls4ml-legacy-py27:v1`): use when `setup.py` is
  absent and the tree uses `keras-to-hls/`, `hls-writer/`, or top-level
  `nnet_utils/`. The selected candidates in this layout are from 2017-2019 and
  use the direct converter script rather than an installed `hls4ml` package.
- `classic-py38-setuptools` (`hwe-hls4ml-classic-py38:v1`): use when `setup.py`
  and `setup.cfg` exist. This includes the later hybrid layout that also has a
  build-system-only `pyproject.toml`; these candidates require Python >=3.7 and
  span the setuptools, pytest, Keras 2, and qonnx history.
- `modern-py310-pyproject` (`hwe-hls4ml-modern-py310:v1`): use when the package
  metadata is solely in `pyproject.toml`, `setup.py` is absent, and the project
  declares Python >=3.10. This layout uses setuptools-scm and optional testing,
  Keras 2, Keras 3, QKeras, ONNX, and PyTorch dependency groups.

The candidate input has 210 rows and 187 unique base commits from 2017-11-16
through 2026-02-16. Six removed-branch qonnx-era bases are not reachable from an
ordinary clone; the template's prepared-image checkout fetches an exact supplied
base SHA when it is missing.

## Repository toolchains and preparation

All profiles provide Git, Bash, Make, GCC/G++, GFortran, CMake, Ninja, Tcl, SWIG,
and common archive/build utilities. They deliberately do not provide proprietary
Vivado/Vitis HLS, Quartus, oneAPI, or Catapult executables or license services.
Do not select a validation route that requires one of those unavailable tools.

Write a complete case-owned `prepare_script` beginning with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

Keep dependency installation and setup in that script, never in `test.sh` or
`regression.sh`. Useful epoch-specific preparation rules are:

- Legacy script trees require Python 2.7 at the oldest selected bases and can
  usually be exercised with `numpy==1.16.6`, `h5py==2.10.0`, `PyYAML==5.3.1`,
  `six<2`, and `enum34<2`. Run the converter
  from `keras-to-hls/` so its sibling `hls-writer` imports resolve. Avoid installing
  modern TensorFlow merely to parse the checked-in Keras JSON/HDF5 examples.
- Setuptools trees should normally use `pip install --no-deps
  --no-build-isolation -e .` after installing only the imports needed by the
  selected behavior. Keep NumPy below 1.25 on Python 3.8. Inspect the exact base's
  `setup.py`, `setup.cfg`, and optional `pyproject.toml` before pinning ONNX,
  TensorFlow, Keras, QKeras, or PyTorch.
- Pyproject-only trees can start with `pip install --no-build-isolation -e .`.
  Then install only the relevant optional group or a compatible explicit subset.
  Distinguish Keras 2/QKeras (`tensorflow<=2.14.1`) from Keras 3 tests
  (`tensorflow>=2.15`, modern `keras`) using the exact base metadata and imports.

Do not initialize submodules globally. Initialize `example-models` only when the
focused dynamic test genuinely consumes its data. Initialize the three
`hls4ml/templates/catapult/ac_*` submodules only for a Catapult-header route that
uses them. The local executor has already checked out the base before the
case-owned preparation runs; do not reset or switch commits and do not read or
apply `gold.patch` in preparation.

## Focused dynamic verification

Prefer the narrowest executable route that exposes the repaired behavior:

- For Python parsers, graph transforms, optimizers, writers, configuration, and
  serialization, create a temporary Python test or invoke a focused pytest node.
  Construct small model/config objects in the script when that avoids downloading
  broad ML stacks.
- For generated HLS code, generate a project under a temporary directory and
  inspect behavior by compiling/running an open-source C++ testbench or by
  executing the relevant Python writer/transform. Output produced by that dynamic
  run may be parsed; reading repository source or a diff to decide PASS/FAIL may
  not replace execution.
- For a C++ template algorithm, a self-contained temporary testbench may provide
  minimal numeric or stream stubs, include the repository header, compile with
  `g++`, run it, and assert output values, bounds, or stream behavior. Do not claim
  proprietary synthesis or simulation occurred.
- For Keras, QKeras, ONNX, or PyTorch changes, use the smallest in-memory model and
  a compatible dependency set. Avoid network datasets, checked-in large model
  suites, and unrelated backend matrices.

Both persisted scripts must be self-contained:

```bash
#!/usr/bin/env bash
set -euo pipefail
tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
```

They may create all auxiliary files under that temporary directory. Use exit
status as the primary signal and emit exact, parseable markers when practical.
`test.sh` must dynamically fail on the base with the intended target signature
and pass after `gold.patch`; `regression.sh` must exercise meaningful related
behavior and pass in both states. Do not duplicate the target assertion in the
regression and do not use source text, task metadata, Git state, or patch contents
as an oracle.

## Known traps

- Many historical upstream tests assume proprietary HLS binaries or headers.
  Absence of those tools is not the intended behavioral failure.
- Old code predates removed NumPy aliases and current HDF5/PyYAML releases. Pin
  packages to the profile's Python version rather than applying compatibility
  edits to the repository.
- The legacy `keras-to-hls.py` argument parser accepts `-c <config.yml>`; it does
  not accept the long spelling `--config`. Run `python keras-to-hls.py --help`
  after checkout and use the exact historical option spelling.
- TensorFlow/Keras/QKeras combinations are tightly coupled and expensive. Install
  them only when the behavior actually crosses that API; otherwise use lower-level
  hls4ml objects, parsers, or writers.
- QKeras 0.9.x imports `pyparsing` from `qkeras.safe_eval` but does not reliably
  install it in the historical Python 3.8 environments. Any Case that installs or
  imports QKeras must also install a Python-compatible `pyparsing` explicitly
  before its import smoke check. Do not wait for the final preparation probe to
  discover the missing transitive dependency.
- Backend names returned by `get_available_backends()` use their actual canonical
  spelling, which is lowercase in the affected classic trees. Inspect the returned
  keys and compare with the exact value; do not assert that an uppercase `Vivado`
  key exists.
- `setuptools_scm` version generation sees the prepared local snapshot rather than
  the upstream tag graph. Do not assert an upstream distribution version unless
  versioning is the repaired behavior.
- `example-models` and Catapult AC libraries are gitlinks in only part of history.
  A missing submodule that the selected case truly requires belongs in preparation;
  an unrelated submodule should remain uninitialized.
- Full pytest files commonly parametrize every proprietary backend. Select a
  focused executable node or construct a smaller case-specific test instead of
  running the full backend matrix.

## Validation contract

The case-owned image must be rendered and built through the supplied local
executor. Every stage runs in a fresh local Docker container with host networking,
the template workdir, 8 CPUs, and 64 GiB memory:

| Stage | State | Script | Required result |
|---|---|---|---|
| `base_test` | base | `test.sh` | intended `fail` |
| `base_regression` | base | `regression.sh` | `pass` |
| `gold_test` | base plus `gold.patch` | `test.sh` | `pass` |
| `gold_regression` | base plus `gold.patch` | `regression.sh` | `pass` |

Use `success` only for this complete observed matrix. For compilation errors,
dependency failures, unusable patches, infrastructure failures, or other blocked
cases, use the exact status and failure-stage definitions from the authoritative
case-validation contract and keep every required result field.
