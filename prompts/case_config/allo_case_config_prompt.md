# Allo repository guidance

Use the repository template at `harness.repos.python.allo:template` and work in
`/workspace/allo`. All repository images are local-Docker profiles; prepared
case containers must use host networking, 8 CPUs, and 64 GiB as enforced by
the local executor.

## Profile selection

Select profiles by ancestry and the checked-in compiler dependency, not by PR
number alone. The 236 admitted candidates split into 4/61/27/114/6/24 rows across
these epochs:

- `legacy-llvm15-py310` (`hwe-allo-legacy-llvm15-py310:v1`): base commits
  before `091ff53d8a4794f3fb94be5e365eca2630302362`. These commits import an
  external HCL dialect and their CI used LLVM 15. The profile pins the nearest
  pre-candidate HCL commit and exposes its Python package.
- `hcl-llvm18-py38` (`hwe-allo-hcl-llvm18-py38:v1`):
  `091ff53d8a4794f3fb94be5e365eca2630302362` is an ancestor, but
  `e3c822f611686efa3c3c936ec581dbbd8b7340ac` is not. The renderer initializes
  only `externals/hcl_mlir`; the case preparation must build that exact gitlink
  with the historical Python 3.8.17 CI environment.
- `hcl-llvm18-py312` (`hwe-allo-hcl-llvm18-py312:v1`):
  `e3c822f611686efa3c3c936ec581dbbd8b7340ac` is an ancestor, but
  `cec32446c333fadd9a75735d1d7c91d0f6ba2314` is not. These commits use Python
  3.12-only generic syntax while retaining the LLVM 18 HCL gitlink layout.
- `integrated-llvm19-py312` (`hwe-allo-integrated-llvm19-py312:v1`):
  `cec32446c333fadd9a75735d1d7c91d0f6ba2314` is an ancestor, but
  `0ea0967f76e75bf5592ea210f300663cf0ccff74` is not. The integrated dialect
  uses LLVM gitlink `fbec1c2a08ce2ae9750ddf3cecc86c5dd2bbc9d8` and pybind11.
- `integrated-llvm21-pybind-py312`
  (`hwe-allo-integrated-llvm21-pybind-py312:v1`):
  `0ea0967f76e75bf5592ea210f300663cf0ccff74` is an ancestor, but
  `a69a0a229466e0d678fdd620571f41df81ce65e7` is not. The LLVM gitlink is
  `1335a05ab8bc8339ce24be3a9da89d8c3f4e0571` and Allo still builds pybind11
  bindings.
- `integrated-llvm21-nanobind-py312`
  (`hwe-allo-integrated-llvm21-nanobind-py312:v1`):
  `a69a0a229466e0d678fdd620571f41df81ce65e7` is an ancestor. The LLVM gitlink
  is `6b09f739c4d085dc39eb9ff220c786bc3aa8c7fb`, and setup requires nanobind
  plus `MLIR_BINDINGS_PYTHON_NB_DOMAIN=allo`.

If ancestry and the `externals/llvm-project` gitlink disagree, do not guess:
record `repo_template_needs_update` with the observed SHA.

## Complete preparation

`prepare_script.sh` must start with the contract shebang and strict mode. The
template has already checked out the requested source, made a source-baseline
commit, and (only for the LLVM 18 profile) materialized the HCL gitlink.

For `legacy-llvm15-py310`, install the checked-out `requirements.txt`, install
Allo editable without replacing the pinned HCL package, and verify imports:

```bash
python -m pip install --upgrade 'pip<25' 'setuptools<70' wheel
python -m pip install -r requirements.txt
python -m pip install --no-deps -e .
python -c 'import allo; import hcl_mlir'
```

For either `hcl-llvm18-*` profile, build the materialized HCL dialect before
installing Allo. Use `$LLVM_BUILD_DIR`, the active profile `python`,
`-DPYTHON_BINDING=ON`, C++17, and at most eight build jobs. Install the generated package from
`externals/hcl_mlir/build/tools/hcl/python_packages/hcl_core`, then install
Allo with `--ignore-requires-python --no-deps -e .`. The repository image
already contains the one-line LLVM Python-binding compatibility patch used by
the historical CI; do not patch or rebuild LLVM in a case.

For every integrated profile, remove `mlir/build`, install the checked-out
requirements, and rebuild the editable Allo extension against the profile's
exact `$LLVM_BUILD_DIR`:

```bash
rm -rf mlir/build
python -m pip install --upgrade 'pip<26' setuptools wheel
python -m pip install -r requirements.txt
python -m pip install --no-build-isolation -e .
python -c 'import allo; import allo._mlir.ir'
```

Do not initialize `externals/llvm-project` in integrated profiles and do not
install AIE, Vitis/Vivado, TAPA, Catapult, XLS, or FPGA runtime stacks unless
the target behavior truly has no software-observable route. Profile selection,
dependency installation, configuration, and generated binding setup belong in
preparation, never in `test.sh` or `regression.sh`.

## Dynamic verification routes

Prefer a temporary Python program created by each script with `mktemp -d` and
removed by `trap`. Execute it with the active `python`. Useful focused routes
include:

- frontend/parser/type fixes: construct a small typed kernel with
  `allo.customize`, inspect the generated MLIR only as output of that dynamic
  compilation, and preferably build/run the LLVM module against NumPy;
- integrated builder or lowering fixes: compile and execute a small LLVM
  kernel, or run one focused pytest node when it is independent of the golden
  test file;
- dataflow fixes: use the CPU `target="simulator"` route with
  `OMP_NUM_THREADS` bounded to the container allocation;
- Vivado/Vitis HLS emitter fixes: use `target="vhls"`,
  `target="vitis_hls"`, or the repository's
  code-generation API and assert on the generated C++ output. Do not invoke
  proprietary synthesis merely to validate deterministic code generation;
- memory/refinement or scheduling changes: compile a small annotated kernel
  and check the resulting MLIR/generated HLS plus any available CPU behavior.

Generated IR or C++ may be parsed because it is output of a real compiler run.
Do not read repository source text, the patch, or Git state to decide pass/fail.
If the behavior under test is implemented in compiled C++ under `mlir/`, run
`cmake --build mlir/build -- -j8` in the target script before the dynamic
probe so both base and gold exercise their own source. For a compiled HCL
gitlink change, use the analogous
`cmake --build externals/hcl_mlir/build -- -j8`. Do not rebuild for Python-only
changes, and do not reinstall dependencies from a verification script.
Emit exact, parseable failure/pass markers between
`HWE_BENCH_RESULTS_START` and `HWE_BENCH_RESULTS_END` where practical.

Keep `test.sh` focused on one behavior repaired by the gold patch.
`regression.sh` must independently compile or execute meaningful related
behavior that passes before and after the patch. Both scripts must create all
temporary inputs internally and contain no checkout, reset, or patch logic.

Run the local executor exactly once and copy its evidence into `result.json`.
The four required outcomes are base target fail, base regression pass, gold
target pass, and gold regression pass, each in a fresh container. Use the
status definitions and failure-stage enums from
`skills/repo-template/references/case-validation-contract.md`
without redefining or weakening them. A compiler/dependency error is not an
intended target failure.
