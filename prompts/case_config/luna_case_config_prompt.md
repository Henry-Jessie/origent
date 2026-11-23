# greatscottgadgets/luna Case Guidance

This addendum applies only to `greatscottgadgets/luna`. The common case prompt
and `skills/repo-template/references/case-validation-contract.md`
remain authoritative for artifact ownership, result schema, status definitions,
script restrictions, and acceptance.

## Template profiles

Use `harness.repos.python.luna:template`, whose workdir is always
`/workspace/luna`. Select exactly one of these existing profiles after inspecting
the checked-out commit's `pyproject.toml`, lockfiles, and imports:

- `legacy-nmigen-py39` / `hwe-luna-nmigen-py39:v1`: nMigen-era trees whose
  metadata and source use `nmigen`, before the December 2021 Amaranth rename.
  The profile supplies Python 3.9.
- `amaranth04-py39` / `hwe-luna-amaranth04-py39:v1`: Amaranth trees before
  the repository adopted `amaranth~=0.5.0`. This includes both Poetry-era
  Amaranth-main snapshots and setuptools projects that require Amaranth 0.4.
  The profile supplies Python 3.9.
- `amaranth05-py311` / `hwe-luna-amaranth05-py311:v1`: trees whose project
  metadata requires Amaranth 0.5 and Python 3.9 or newer. The profile supplies
  Python 3.11.

The profile images contain a full-history clone plus Git, GCC, make, libusb
runtime/development files, Icarus Verilog, and Yosys. Candidate commits have an
empty `.gitmodules`; do not initialize submodules unless the selected commit
actually contains a non-empty submodule declaration.

## Commit-specific preparation

Always provide a complete case-owned `prepare_script`. Do not checkout or reset
the repository in that script; the renderer performs checkout first. Install
dependencies globally in the prepared image so `test.sh` and `regression.sh`
run under the image's ordinary `python` without relying on an interactive shell.

Historical dependency metadata needs deliberate handling:

- Old nMigen locks name repositories and distributions that were later renamed
  to Amaranth. A current Poetry resolution can report that `nmigen-boards` has
  the distribution name `amaranth-boards`. Read the selected commit's lock and
  install its exact `resolved_reference` Git revisions. These packages commonly
  need `pip==23.3.2`, `setuptools==57.5.0`, `wheel==0.37.1`,
  `setuptools_scm==5.0.2`, `MarkupSafe==2.0.1`, and
  `pip --no-build-isolation`; install Luna itself editable with `--no-deps`.
- Some Amaranth/Poetry commits have a checked-in lock whose content hash no
  longer matches `pyproject.toml`. Do not regenerate the lock or silently use
  current Git heads. Install the exact Amaranth, boards, SoC, and USB-protocol
  revisions recorded by that commit. Historical Amaranth builds work with the
  Python 3.9 profile and may need the older pip/setuptools/wheel trio plus
  `setuptools_scm==7.1.0` and `--no-build-isolation`.
- Amaranth 0.4 setuptools metadata often references
  `amaranth-boards@main`. Current board releases require Amaranth 0.5 and cannot
  satisfy `amaranth~=0.4.0`. Install a compatible historical boards revision
  and the commit's intended USB-protocol generation first, then install the
  Luna checkout editable with `--no-deps`. The profile default demonstrates a
  known-compatible Amaranth 0.4.5 dependency snapshot; adapt it only when the
  selected commit's metadata proves a different revision is required.
- Amaranth 0.5 setuptools commits normally support `python -m pip install -e .`.
  Keep the package constraint in `pyproject.toml`; do not upgrade across the
  0.4/0.5 profile boundary.

Preparation must finish all dependency installation and any generated-code or
configuration setup. Do not defer setup to either test script. Do not use the
physical-device Jenkins path (`ci-scripts/test.sh`, USB hub control, or Cynthion
self-test) for local validation; it assumes attached hardware.

## Dynamic verification routes

Luna's focused verification is primarily Python-driven nMigen/Amaranth
simulation and elaboration:

- Older trees embed `unittest` cases in modules. Focus a single case with a
  command such as `python -m luna.gateware.<module> <TestClass>.<test_method> -v`.
- Newer trees use `tests/`; focus with
  `python -m unittest tests.<module>.<TestClass>.<test_method> -v`.
- A self-contained script may embed a temporary Python `unittest` class using
  `LunaGatewareTestCase`, `LunaUSBGatewareTestCase`, and the repository's domain
  decorators. Exercise signal-level behavior in the nMigen/Amaranth simulator.
- For structural clock-domain or elaboration repairs, compile a constructed
  design with `amaranth.back.rtlil.convert` and assert properties of the
  generated RTLIL. Parsing compiler output is dynamic verification; reading
  repository source text is not.
- Descriptor and request-handler changes can construct descriptor collections,
  elaborate the handler, and simulate requests, stalls, handshakes, offsets,
  and transmitted bytes. Pure-Python ROM generation may support a test when it
  executes the repaired algorithm, but prefer a signal-level simulator check
  when practical.

Create any temporary testbench inside the invoking shell script and clean it
with a trap. The scripts must not persist auxiliary files, inspect source text
or diffs to decide outcomes, or use patch/reset/checkout operations. Use a
specific behavioral assertion and, when practical, emit:

```text
HWE_BENCH_RESULTS_START
TEST: <focused behavior> ... PASS|FAIL
HWE_BENCH_RESULTS_END
```

`regression.sh` should exercise a distinct but directly related invariant, such
as the zero-offset stream path, a normal USB transfer/NAK path, an ordinary
scalar synchronizer, or consecutive descriptor indexes. Avoid the full suite
once a focused pair establishes the required matrix.

## Validation requirements

Use the case-owned prepared image and build context supplied under `Current
Case`. The local executor must run the same `test.sh` and `regression.sh` bytes
in four fresh containers:

| Stage | Expected result |
|---|---|
| base test | intended target failure |
| base regression | pass |
| gold test | pass |
| gold regression | pass |

Every container must use local Docker, host networking, `/workspace/luna`, 8
CPUs, and 64 GiB memory. Inspect all executor logs and copy its actual results
into `result.json`. Use the exact status meanings from
`skills/repo-template/references/case-validation-contract.md`; do
not label dependency, infrastructure, or unrelated compilation errors as the
intended base failure.
