# cocotb Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract owns artifact ownership, script restrictions, the four-container
matrix, result fields, status meanings, and acceptance.

## Repository Profiles

Repository: `cocotb/cocotb`

Template: `harness.repos.python.cocotb:template`

Workdir: `/workspace/cocotb`

Choose the profile from files present at the checked-out base commit:

- `legacy-py36-make` (`hwe-cocotb-py36-make:v1`) is for the early tree with
  root `cocotb/` and `makefiles/Makefile.sim`, but without `setup.py` or
  `src/cocotb`. It uses Python 3.6 and the Debian Buster-era Icarus, Verilator,
  GHDL, GCC, and Make toolchain.
- `classic-py38-setuptools` (`hwe-cocotb-py38-setuptools:v1`) is for a root
  `cocotb/` package with `setup.py` and without `src/cocotb`. It uses Python
  3.8 and installs the checkout as an editable package.
- `modern-py311-src` (`hwe-cocotb-py311-src:v1`) is for the `src/cocotb`
  package layout with `pyproject.toml`. It uses Python 3.11 and installs the
  checkout as an editable package.

Do not select a profile from the PR date. The late-2023 layout transition is
close to a version boundary, while branch bases and backports can differ from
calendar order. Inspect the checked-out files.

Python 3.6 is required for the earliest selected commits. Their logging layer
uses interfaces removed by later Python releases, so an early failure under a
newer interpreter is an environment error rather than the intended behavioral
signal. Conversely, current selected commits require Python 3.9 or newer.

## Complete Case Preparation

A case-owned `prepare_script` replaces the profile default completely. It must
therefore prepare the checked-out source before either test runs.

For `legacy-py36-make`, verify `makefiles/Makefile.sim` and run a small existing
Icarus target that exercises the same build path as the case. Do not import the
root package from a standalone Python process: these revisions load the
simulator extension only inside a simulator process.

For `classic-py38-setuptools`, use:

```bash
python -m pip install --upgrade 'pip<25' 'setuptools<70' wheel
python -m pip install -e .
cocotb-config --version
```

For `modern-py311-src`, use:

```bash
if grep -q 'setuptools>=77' pyproject.toml; then
  python -m pip install --upgrade pip setuptools wheel 'setuptools-git-versioning>=3,<4'
else
  python -m pip install --upgrade 'pip<26' 'setuptools<76' wheel
fi
python -m pip install --no-build-isolation -e .
cocotb-config --version
```

This split follows the checked-in build requirement. Older `src/` revisions
call a distutils file-copy interface that is incompatible with newer
setuptools, while later revisions explicitly require setuptools 77 or newer
and use `setuptools-git-versioning`.

Install only case-specific Python test dependencies needed by the chosen
entrypoint. Icarus Verilog, Verilator, and GHDL are already available in every
profile.

## Verification Guidance

Both validation scripts run from fresh containers created from the prepared
base image. The executor later applies `gold.patch` to another pair of fresh
containers. The target and regression scripts must therefore contain all
temporary Python modules, HDL sources, Makefiles, and expected values they use;
do not depend on a test file introduced by the gold patch.

Use the narrowest executable behavior that demonstrates the change:

- a temporary cocotb module run against a small existing HDL design;
- one existing simulator-backed test selected through `MODULE`, `TESTCASE`, or
  the revision's supported runner;
- a focused `pytest` test for simulator-independent types and utilities;
- a small HDL design under `/tmp` when repository examples add unrelated work.

The early Makefile flow includes the repository's root
`makefiles/Makefile.sim`. Classic revisions normally expose Makefiles through
`cocotb-config --makefiles`; modern revisions may use either that interface or
their checked-in test runner. Determine the supported command from the checked-
out tree instead of copying a command from another epoch.

Editable installation makes Python source edits visible without reinstalling.
When a patch changes C/C++ simulator interfaces, packaging metadata, generated
files, or extension build inputs, both `test.sh` and `regression.sh` must rebuild
or reinstall before execution so the base and gold containers run binaries
from their current source state. Legacy Makefile cases should let Make rebuild
the simulator library from changed inputs.

The target script must fail on the base source for the reported behavior and
pass after the gold patch. `regression.sh` must exercise a related behavior that
passes in both states. A source-text search, diff check, import-only command, or
version print is not a behavioral test.

## Historical Test Details

- Old test Makefiles sometimes assign `MODULE` directly. A command-line Make
  variable still overrides that assignment; set `PYTHONPATH` explicitly when
  the temporary module lives under `/tmp`.
- Python 3.8's `python-config --libs` omits the embedding library. Classic
  revisions whose Makefile still uses that output must receive
  `PYLIBS="$(python-config --embed --libs)"` on the Make command line. Confirm
  that cocotb actually starts and that the result XML contains a test case;
  some old simulator launchers return zero after a shared-library load error.
- Several historical Makefile runners return zero even when cocotb records a
  failed test. Set a case-owned `COCOTB_RESULTS_FILE`, parse its JUnit failure
  and error elements, and require at least one test case before declaring PASS.
- Simulator names, language choices, and test-selection variables changed over
  time. Read the local Makefile or runner before choosing `SIM`, `TOPLEVEL_LANG`,
  `MODULE`, and `TESTCASE`.
- Some tests support only commercial simulators or one HDL language. Do not
  treat a skip as a fail-to-pass result. Build an equivalent open-source
  stimulus when the behavior is observable with Icarus, Verilator, or GHDL.
- Clean or isolate simulator build directories between unrelated commands when
  their selected module, top level, or language differs.
- Aggregate suites can contain unrelated failures on historical commits. Keep
  the target focused and use a separate, related regression.

## Prepared Case Resources

Render a case-owned prepared image and use the local executor. It supplies four
fresh containers with host networking, 8 CPUs, 64 GiB memory, and
`/workspace/cocotb` as the workdir. Apply the status definitions and acceptance
rules from the case-validation contract without redefining them here.
