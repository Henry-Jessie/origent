# Glasgow repository addendum

Use this addendum with `common_case_config_prompt.md` for exactly one
`GlasgowEmbedded/glasgow` case. The case-validation contract remains authoritative
for artifact ownership, status definitions, result fields, and acceptance.

## Repository profiles

The template import is `harness.repos.python.glasgow:template`; every profile uses
`/workspace/glasgow`.

- `legacy-setuptools-py39` uses `hwe-glasgow-legacy-setuptools-py39:v1` and
  CPython 3.9. Select it when `software/pyproject.toml` is absent, when the tree is
  the original root-level Migen prototype, or when `software/setup.py` exists.
  This covers both the 2018 `gateware/mpsse.py` tree and the later setuptools
  software layouts.
- `pdm-py311` uses `hwe-glasgow-pdm-py311:v1` and CPython 3.11 on Debian
  Trixie. Select it when `software/setup.py` is absent,
  `software/pyproject.toml` uses `pdm.backend`, and its `requires-python`
  accepts Python 3.11 (including the historical `~=3.9` and `~=3.10`
  ranges).
- `pdm-py313` uses `hwe-glasgow-pdm-py313:v1` and CPython 3.13 on Debian
  Trixie. Select it when the PDM manifest requires Python 3.13. Trixie also
  provides SDCC 4.5 for the C23 firmware epoch.

Determine the profile from files at the supplied `base_sha` with `git cat-file`
and `git show`; do not infer it solely from PR number or creation date. In
particular, candidate dates and commit topology do not provide a reliable Python
boundary.

## Build and preparation guidance

The repository combines Python host software, Migen or Amaranth gateware, and
8051 FX2 firmware. Base images provide Git, GCC/G++, make, libusb headers, SDCC,
Yosys, Icarus Verilog, and Verilator. The repository template materializes
`vendor/libfx2` before replacing the original checkout metadata with the
case-owned source snapshot; do not attempt to run `git submodule` in the
case-owned `prepare_script`.

Make `prepare_script.sh` complete for the selected commit:

- For the original root-only Migen tree, install `migen` and verify that its
  Python module imports.
- For setuptools trees, install a Python-3.9-compatible pip, setuptools, wheel,
  and `setuptools_scm`, then install `./software` editable.
- For PDM trees, install or upgrade pip, setuptools, wheel, and `pdm-backend`,
  then use `python -m pip install --no-build-isolation -e ./software` and verify
  `import glasgow.cli`. Install optional groups or extra test dependencies only
  when the focused dynamic route needs them.
- Some late-setuptools and early-PDM manifests specify an unversioned Amaranth
  Git dependency whose current main branch is incompatible with their
  historical vendor API. For either build backend, when the base manifest
  contains the `git+https://github.com/amaranth-lang/amaranth` dependency
  (possibly with extras), pin `amaranth==0.4.2` after the editable install
  and only then verify `import glasgow.cli`.
- Firmware cases need the checked-out libfx2 source built before Glasgow's
  firmware: `make -C vendor/libfx2/firmware/library all`, followed by the
  appropriate focused `make -C firmware` command. The legacy profile carries
  SDCC 4.2; the Python 3.11 and 3.13 PDM profiles carry SDCC 4.5 for firmware
  using `--std=c23`.

Dependency installation, generated artifacts, and libfx2 compilation belong in
`prepare_script.sh`, not in either validation script. Do not switch commits or
apply the gold patch during preparation.

## Focused dynamic verification

Prefer a small behavior-specific Python unit test or HDL simulation. Useful
routes include:

- `python -m unittest gateware/mpsse.py` for the original Migen command-engine
  simulations;
- `python -m unittest <glasgow.applet...test module>` for applet simulations;
- `python -m unittest tests.gateware.<module>` from `software/`, or the
  equivalent installed module, for newer gateware;
- a self-contained temporary Python `unittest` that instantiates the affected
  Migen/Amaranth component, drives inputs, runs the simulator, and asserts the
  externally visible stream, pin, timing, or protocol behavior;
- a focused firmware compile plus a behavioral host-side encoder/decoder test
  when the repair crosses the firmware/software boundary.

Test discovery and decorators vary substantially across history. Inspect the
base tree before naming modules. Synthesis and physical-hardware tests may be
skipped by decorators; a skipped target is not evidence for the repaired
behavior. Prefer simulator-backed tests that run without a Glasgow device.

Both scripts must create temporary benches, VCDs, captures, or fixtures under a
directory made with `mktemp -d` and remove it with a trap. They must not leave
auxiliary files in the repository. The target test should emit distinct,
parseable failure and pass markers around its behavioral assertion. The
regression script must exercise a nearby invariant with a different stimulus or
code path; it cannot merely rerun the target test or perform an import-only
check.

Avoid broad suites once the focused pair proves the behavior. Do not require a
physical USB device, proprietary FPGA tools, exact incidental diagnostics, or
static source inspection as the result signal.

## Validation

Use the case-owned prepared image and the supplied local executor. It must run
all four contract stages in fresh host-networked containers with 8 CPU and 64
GiB:

1. base `test.sh`: intended behavioral failure;
2. base `regression.sh`: pass;
3. gold `test.sh`: pass;
4. gold `regression.sh`: pass.

Use only the statuses and failure meanings defined in
`skills/repo-template/references/case-validation-contract.md`.
Classify a durable missing repository dependency or incorrect profile boundary
as `repo_template_needs_update`; classify case-specific non-reproducibility or
task limitations according to that contract.
