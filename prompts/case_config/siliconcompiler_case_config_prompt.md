# SiliconCompiler Case-Configuration Addendum

Use this addendum together with the common case prompt and the authoritative
case-validation contract. It describes repository-specific environment and test
routes; it does not relax the contract's artifact, status, or acceptance rules.

## Profiles and selection

The template import is
`harness.repos.python.siliconcompiler:template`, and its workdir is
`/workspace/siliconcompiler`.

- `legacy-py39-setuptools` uses repository image
  `hwe-siliconcompiler-legacy-py39:v1`. Select it when the supplied base commit
  contains top-level `setup.py`. Among the selected candidates, this is the
  139-row March 2021 through August 2024 epoch. It includes an early
  requirements/setup.py layout and a later scikit-build pyproject/setup.py
  layout; Python 3.9 is supported across that history.
- `modern-py311-pep621` uses repository image
  `hwe-siliconcompiler-modern-py311:v1`. Select it when the supplied base commit
  has top-level `pyproject.toml` but no `setup.py`. Among the selected candidates,
  this is the 60-row September 2024 through May 2026 PEP 621/setuptools-scm epoch.

Do not select a profile by PR number alone. Verify the base tree's build files.
If neither layout matches, record the profile-selection failure required by the
contract rather than inventing a case-local profile.

## Repository environment and preparation

Both images provide Git and Git LFS (with LFS smudging disabled), Bash, GNU build
tools, CMake/Ninja/SWIG, Graphviz/Xvfb, Tcl, and common open-source HDL tools:
Icarus Verilog, Verilator, GHDL, Yosys, nextpnr-ice40, and IceStorm. Submodules
exist in parts of the old history but are not initialized in repository images.
Initialize only the exact submodule required by the selected case, after checkout,
inside the case-owned `prepare_script`.

The legacy profile additionally provides Bison, Flex, and zlib development headers
for the historical scikit-build/OpenROAD LEF extension. It pins `wheel<0.46` so
commits that require `packaging<24` remain internally consistent.

Before replacing the original checkout metadata with the synthetic source
baseline, the template preserves every gitlink from the selected commit. A
case-owned preparation script can therefore initialize one exact historical
submodule after checkout without initializing the rest of the repository.

`prepare_script` must be complete for its exact commit. Useful observed patterns:

- Earliest setup.py-only trees need `python -m pip install -r requirements.txt`
  followed by `python -m pip install -e .` and explicit pytest packages.
- Legacy scikit-build trees define build requirements in `pyproject.toml` and test
  extras through `setup.py`; use the profile's already installed compatible
  setuptools/scikit-build/Cython and CMake-before-4 tooling and normally install with
  `python -m pip install --no-build-isolation -e '.[test]'`.
- Modern PEP 621 trees normally install with
  `python -m pip install -e '.[test]'`. Do not assume the dependency set or pytest
  markers are identical across commits. Preserve the profile's setuptools-scm 8.x
  and wheel-below-0.46 compatibility pins when the commit constrains
  `packaging<24`, and finish preparation with `python -m pip check`. The template
  preserves the original checkout's setuptools-scm version in
  `SETUPTOOLS_SCM_PRETEND_VERSION_FOR_SILICONCOMPILER` before creating the prepared
  baseline; do not unset or replace that hint.
- Run the preparation from `/workspace/siliconcompiler`. Do not check out/reset a
  commit or read/apply `gold.patch` in the preparation script.

The normal Python regression entry point is pytest. Historical CI used
`pytest -n auto --import-mode=append -m "not eda"`; recent CI runs from a separate
directory and uses `-m "not eda and not docker"`. For an HWE case, use only a
focused test or a small related test slice. Avoid Docker-marked tests because case
containers do not receive a Docker socket. EDA-marked tests are suitable only when
their exact required tool is present and the observed run is local and bounded.

## Focused dynamic verification routes

Prefer the smallest route that observes the repaired behavior:

- For public Python APIs, create a temporary Python/pytest program inside the
  script, invoke the API, and assert returned values, raised exceptions, scheduler
  state, or generated runtime artifacts.
- For scheduler/flowgraph defects, define minimal temporary in-process tasks and a
  small graph. Execute it and inspect public record/history status or output files;
  do not substitute source inspection for execution.
- For tool-driver defects, create temporary RTL and a minimal `Chip` flow, then run
  the relevant installed simulator/synthesis tool and assert its exit status and
  produced log/artifact. Check the executable during preparation.
- Existing focused pytest nodes may be run as supporting regression evidence, but
  both persisted scripts must remain self-contained and may not depend on tests
  introduced only by `gold.patch`.

Emit unambiguous markers such as:

```text
HWE_BENCH_RESULTS_START
TEST: siliconcompiler_<behavior> ... PASS
HWE_BENCH_RESULTS_END
```

Choose distinct exact base-failure and gold-pass signatures around the intended
behavior. A Python traceback, missing executable, import error, compilation error,
or unrelated timeout is an `error`, not the intended base `fail` signal.

## Historical traps

- Do not assume `setup.py`, `requirements.txt`, or optional dependency groups exist
  in every commit. The packaging transition is the profile boundary.
- Old requirements are broadly specified and can resolve differently today. Keep
  the legacy profile's pip/setuptools/wheel/scikit-build pins unless direct evidence
  for the case requires a commit-specific addition.
- Old `.gitmodules` files can be empty or can name large design repositories. Do
  not initialize all submodules.
- Many ASIC/FPGA examples require PDKs, licensed tools, remote servers, display
  services, or large external design data. Prefer a pure-Python or installed
  open-source-tool reproduction unless that external dependency is the repaired
  behavior itself.
- Tests and API locations move substantially across this history (`core.py`, schema,
  flowgraph, and scheduler packages). Inspect the selected base tree rather than
  applying a current-tree command mechanically.
- Pytest marker names and recommended invocation changed over time. Keep the smoke
  narrow and do not launch the full repository suite.

## Validation requirements

Write one complete case-owned `prepare_script`, plus exactly one self-contained
`test.sh` and one distinct meaningful `regression.sh`. The local executor owns the
base checkout, prepared-image build, baseline restoration, patch application, and
four fresh containers. Every fresh validation container must use host networking,
the template workdir, 8 CPUs, and 64 GiB memory.

The required matrix remains: base test fails with the intended signature, base
regression passes, gold test passes with its intended signature, and gold regression
passes. Use the status definitions and complete result schema in
`skills/repo-template/references/case-validation-contract.md` exactly.
Generation without mechanical acceptance and independent local-Docker reverify is
not an accepted case.
