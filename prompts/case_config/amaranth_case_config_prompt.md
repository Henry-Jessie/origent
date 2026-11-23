# Amaranth Case-Configuration Addendum

This addendum applies only to `amaranth-lang/amaranth`. Follow the common Case
prompt and `skills/repo-template/references/case-validation-contract.md`
for artifact ownership, required fields, result enums, status definitions, and
acceptance. In particular, use the contract meanings of `success`,
`task_quality_issue`, `uncreatable`, and `repo_template_needs_update` without
weakening them here.

## Profile selection

Use the existing `unified-py311` profile for every admitted candidate. Its
repository-level image is `hwe-amaranth-py311:v1`, its base is
`python:3.11-bookworm`, and its workdir is `/workspace/amaranth`.

The selected history contains 130 rows and 125 unique base commits from 2020-02
through 2025-12. Python 3.11 satisfies every observed `python_requires` or
`requires-python` range. Direct prepared-image probes passed for the 2020 nMigen
`setup.py` tree, the 2023 setuptools/PEP 517 tree, and the recent PDM tree, so
the packaging transitions do not require separate profiles. There are no
submodules in the inspected candidate epochs.

The image provides Git, GCC/G++, Make, Icarus Verilog, Verilator, native Yosys,
YoWASP Yosys and SMTBMC, Z3, Boolector, coverage, setuptools, setuptools-scm,
and PDM's build backend. `YOSYS` selects `yowasp-yosys`, while
`AMARANTH_USE_YOSYS=system` makes Amaranth use that executable through its
system-tool adapter.

## Complete case preparation

The renderer checks out the requested base and replaces upstream history with a
local source-baseline snapshot before the case-owned `prepare_script` runs.
Write a complete preparation script for that state; do not check out commits,
apply the gold patch, or put dependency setup in either test script.

Most cases need an editable install. Use this packaging-aware pattern, adding
only dependencies genuinely required by the selected dynamic verification:

```bash
if [[ -f pyproject.toml ]] && grep -q '^\[tool\.pdm\.version\]' pyproject.toml; then
    PDM_BUILD_SCM_VERSION=0.0.0 python -m pip install --no-build-isolation --editable .
else
    python -m pip install --no-build-isolation --editable .
fi
```

The temporary PDM version override is necessary because the prepared source
snapshot has no upstream release tags; do not persist it in the image runtime.
The base image pins setuptools-scm below 8 because historical setuptools code
calls the pre-8 `setuptools_scm.git.parse` API. Do not upgrade setuptools-scm in
a case unless the selected commit demonstrably requires it.

History-specific layouts matter:

- 2020 candidates use the `nmigen` package and tests under `nmigen/test`.
- The project was renamed to `amaranth`; later candidates use `amaranth` and
  top-level `tests`.
- Packaging moves from `setup.py`, through setuptools in `pyproject.toml`, to
  the PDM backend. Do not assume that `pdm` itself or a lockfile is present.
- Early simulation uses `nmigen.back.pysim` and generator processes with
  `Tick`; later simulation uses `amaranth.sim`, with both generator and async
  context APIs depending on the commit.
- Historical RTLIL/Verilog conversion may impose a Yosys version floor. Prefer
  the configured `yowasp-yosys`; native Debian Yosys is present mainly as a
  fallback and is too old for some recent conversion paths.

## Dynamic verification routes

Prefer a narrow executable reproduction of the changed behavior plus an
independent related regression. Useful patterns include:

- `python -m unittest -v <module>.<TestCase>[.<method>]` when an existing test
  exercises meaningful unchanged behavior;
- a self-contained Python program that elaborates an nMigen/Amaranth module,
  runs `Simulator`, drives signals, and asserts sampled values;
- a self-contained Python program that exercises HDL AST, wiring, metadata,
  tracer, or build APIs and asserts their observable return values, exceptions,
  diagnostics, or generated artifacts;
- RTLIL or Verilog conversion followed by YoWASP Yosys, Icarus, or Verilator
  when the patch affects lowering or emitted hardware behavior.

Both `test.sh` and `regression.sh` must create temporary stimuli or testbenches
internally and clean them with `mktemp -d` plus a trap when files are needed.
Do not copy a gold-added repository test into the checkout. Do not decide the
result by reading source text, diffs, or task metadata. Capturing and checking
runtime stderr is valid when the changed behavior is a runtime diagnostic or an
unraisable exception, but the exact signal must be attributable to the target
behavior rather than an unrelated failure.

Avoid broad documentation builds and full vendor toolchains unless the case
requires them. Full-suite discovery is useful as a regression only when it
comfortably fits the 1,200-second script allowance; focused unit modules or
neighboring API behavior are usually clearer and faster.

## Required validation

Render a case-owned prepared image from `hwe-amaranth-py311:v1` with the complete
case-owned `prepare_script`. The executor must verify metadata and use
`/workspace/amaranth`. Run these four stages in four fresh local Docker
containers with host networking, `8 CPU`, and `64Gi` memory:

| Stage | Script | Required result |
|---|---|---|
| `base_test` | `test.sh` | intended target failure |
| `base_regression` | `regression.sh` | pass |
| `gold_test` | the same `test.sh` | pass |
| `gold_regression` | the same `regression.sh` | pass |

Use an exact base failure signature and gold pass signature emitted by the
dynamic run. An import, compile, dependency, or simulator error counts as
`error` unless it is itself the intended user-visible behavior. Generation is
not acceptance: inspect every executor log, write the complete contract-shaped
`result.json`, and require independent local-Docker reverify.
