# YosysHQ/apicula case-configuration guidance

Use the repository template profile `python311-yowasp` for every Apicula case.
The profile is rendered as `hwe-apicula-python311-yowasp:v2`, uses
`python:3.11-bookworm`, and checks out the full repository at `/workspace/apicula`.
Case-owned prepared images must retain that workdir and use host networking with
8 CPUs and 64 GiB of memory for each fresh validation container.

## Repository and profile evidence

The 77 selected candidates span March 2020 through April 2026.  The first 2020
row predates the `apycula/` package and keeps `gowin_pack.py`, `chipdb.py`, and
other modules at the repository root.  Subsequent rows use `setup.py` and the
`apycula/` package.  Generated chip databases move from pickle (2021–2025) to
compressed MessagePack (`*.msgpack.xz`) in 2026; Python 3.9 becomes the declared
minimum in late 2025.  These are dependency-format changes rather than a
durable runtime boundary for source-level cases, so one Python 3.11 profile is
used.  The image includes the historical dependency superset (`numpy`, `pandas`,
`Pillow`, `openpyxl`, `crcmod`, `crc`, `msgspec`, `fastcrc`, `msgpack`, and
`cattrs`) and YoWASP `yosys` and Gowin `nextpnr` commands.

## Preparation and exploration

The case-owned `prepare_script` runs after checkout and must be complete: install
only commit-appropriate dependencies, create generated data only when the case
actually needs it, and leave the tree ready for both test scripts.  It must not
read or apply `gold.patch`, switch commits, or decide pass/fail.  A package-era
case may use `python -m pip install --no-build-isolation -e .`; the image already
provides the dependency superset and sets `PYTHONPATH` to both the repository and
`apycula/` directories for the old root layout.  Do not invoke the Makefile's
full chip-database build unless a case explicitly supplies the vendor Gowin EDA
inputs through its preparation; `GOWINHOME` is a stable placeholder, not a
licensed vendor installation.

Prefer deterministic source-level or software-driven checks over physical FPGA
hardware.  Useful focused routes include:

* `python -m py_compile` and direct imports of the changed Apicula module;
* constructing small bit matrices and exercising `apycula.bitmatrix` packing,
  transforms, and checksums;
* creating a temporary textual bitstream and exercising `apycula.bslib` read/write
  behavior (including compression, slots, and CRC paths when present);
* exercising parser/codec helpers with minimal in-memory records and checking
  semantic fields, lengths, or round-trip equality;
* when a change affects a Verilog primitive/example, synthesize a tiny design with
  `yosys` and, only when the generated JSON is sufficient, run
  `nextpnr-himbaechel`/`gowin_pack` without requiring hardware.

Several historical `apycula` modules read a device from `sys.argv[1]` at import
time (notably `fuse_h4x`, and modules that import it through `chipdb` or
`gowin_pack`).  Any preparation or dynamic probe that imports those modules must
set a harmless device first, for example
`sys.argv = ["probe", "GW1N-4"]`, or import only a module that does not traverse
that path.  A bare `python -c 'import apycula.gowin_pack'` is not a valid
preparation check for those commits.

Historical traps to account for:

* pre-package commits import sibling root modules and may not have `setup.py`;
* pickle-era modules and MessagePack-era modules expose different chip-database
  filenames and serializers;
* `crcmod`/`crc` and `fastcrc` are not interchangeable APIs, so import the API
  used by the selected commit;
* generated `*.pickle`, `*.msgpack.xz`, vendor DAT/FSE/TM files, and licensed
  Gowin tools are not guaranteed to exist in a checkout;
* examples and Makefiles often invoke external Yosys/nextpnr and board-specific
  constraints.  Avoid physical-device or openFPGALoader tests.

`test.sh` and `regression.sh` must be self-contained, start with
`#!/usr/bin/env bash` and `set -euo pipefail`, create temporary inputs internally,
and use a real dynamic Python/HDL verification.  `test.sh` should fail on the
base commit with a concise semantic signature and pass after `gold.patch`;
`regression.sh` must cover a related invariant and pass on both states.  Do not
read source text, diffs, metadata, or `gold.patch` to manufacture a result, and
do not use patch/reset/checkout operations in either test script.

## Required result matrix

The local executor owns checkout, preparation-image rendering/building, patch
application, and fresh containers.  It must observe:

| stage | state | expected |
|---|---|---|
| `base_test` | base only | intended target assertion fails |
| `base_regression` | base only | related invariant passes |
| `gold_test` | base + `gold.patch` | target assertion passes |
| `gold_regression` | base + `gold.patch` | related invariant passes |

Record the complete `result.json` schema and use the status definitions in
`skills/repo-template/references/case-validation-contract.md`;
in particular, distinguish an
unrelated execution error from an intended `fail`, and do not treat generation
alone as acceptance.  Independent local-Docker reverify must rebuild the
prepared image from the recorded preparation script and repeat all four stages.
