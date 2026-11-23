# PYNQ repository addendum

## Profile and image

Use the single repository profile `py38-gnu-hdl` from
`harness.repos.jupyter_notebook.pynq:template`.

- Repository: `Xilinx/PYNQ`
- Prepared-image workdir: `/workspace/pynq`
- Repository image: `hwe-pynq-py38-gnu-hdl:v1`
- Base image: `python:3.8-bookworm`
- Host validation resources: host networking, 8 CPUs, 64 GiB memory, and the
  template workdir in every fresh container.

The profile spans all admitted candidates (2017-02 through 2022-10). Python 3.8
is intentional: the early `python/` subtree uses `asyncio.coroutine` and legacy
distutils-era code, while the late root package declares Python >=3.5.2 and adds
`pynqutils`/`pynqmetadata`. The template's profile preparation selects the
historical `python/` package root when present, installs a `.pth` path, supplies a
portable `libsds_lib.so` stub for the old CFFI import, and links the early
Pynq-Z1 bitstream metadata. It does not build board-specific ARM extensions.
The image also includes the optional `pyeda` dependency used by historical
logictools imports so software-only cases can import those modules without
building board firmware.

The repository contains an `embeddedsw` gitlink in later commits. Do not initialize
it unless a case's own preparation demonstrably needs an embedded-board build;
host-side Python tests and Verilog checks do not require it.

## Build and test surface

Observed history includes:

- 2017 `python/setup.py` with package code below `python/`;
- 2017-2022 root `setup.py` (versions 1.5 through 3.x), with a 2020 pytest
  suite and architecture-conditional C extensions;
- late requirements for `cffi`, `numpy`, `nest_asyncio`, `pynqutils`, and
  `pynqmetadata`;
- `pytest.ini` selecting `tests/` in 2020+ trees;
- board Tcl/bitstream, MicroBlaze C, and Verilog sources.

Prefer focused, host-runnable Python tests using the repository's mock-device
helpers (`tests/mock_devices.py` and, in the earliest tree,
`python/pynq/tests`). Typical commands are:

```bash
python -m pytest -q tests/test_mmio.py
python -m pytest -q tests/test_registers.py tests/test_gpio.py
python -m pytest -q pynq/tests/test_mmio.py
iverilog -g2012 -o /tmp/pynq-sim <temporary-testbench>.v <repository-module>.v
vvp /tmp/pynq-sim
```

A case may create temporary testbench or stimulus files under `/tmp` during the
script and must remove or contain them within that execution. Use software mocks
for MMIO, GPIO, overlay metadata, register maps, XRT, and device-tree behavior;
the container has no FPGA fabric, `/dev/mem`, PL server, ARM cross compiler,
Vivado, XRT runtime, or board peripherals.

For early hardware-coupled tests, do not treat `/sys/devices/soc0`, `/dev/mem`,
or FPGA-manager failures as a repository-template defect. Instead load the target
module with a minimal `sys.modules` package stub and fake MMIO/device object, or
select a pure parser/utility path. A focused software test must create its own
temporary fixture and expose a behavioral assertion that can fail on the base and
pass after the PR patch; a related mock invariant belongs in `regression.sh`.

Commit-specific preparation belongs entirely in `prepare_script`. It may set the
`.pth` import path, install a small historical dependency compatibility pin, build
an explicitly needed portable host helper, or generate metadata needed by the
focused test. It must not inspect or apply `gold.patch`, change commits, or decide
test outcomes. Do not put checkout, dependency installation, or generated-code
setup in `test.sh` or `regression.sh`.

## Historical traps

- Early commits keep the package under `python/pynq`; later commits use
  `/workspace/pynq/pynq`.
- Root-layout releases before the 2020 device abstraction can eagerly construct
  `ps.Clocks` while importing `pynq`, which tries to mmap `/dev/mem`. For those
  commits, do not import the package initializer. In each self-contained test,
  create a temporary/stub `pynq` package in `sys.modules`, give it the repository
  package directory as `__path__`, stub only the hardware-facing sibling symbols
  needed by the target, and load the target module with
  `importlib.util.spec_from_file_location`. This is the normal portable test route,
  not a template failure. Keep the stubs in the test process; do not persist a
  replacement package.
- Early `pynq` import expects Pynq-Z1 `bitstream/base.tcl` and attempts to load
  `/usr/lib/libsds_lib.so`; use the template's compatibility setup rather than
  board hardware.
- `setup.py install` can try to compile ARM/video extensions or invoke board
  overlay delivery. Avoid it on x86; use the prepared `.pth` path and targeted
  Python execution.
- Importing the full package may emit deprecation/resource warnings. Do not use
  warning formatting as the target signature unless the public behavior requires
  it.
- Tcl parsers, HWH/XCLBIN metadata, MicroBlaze programs, and FPGA-manager paths
  are software-testable only with supplied fixtures or mocks. Do not require
  `/sys`, `/dev/mem`, a PL server, XRT, or Vivado.
- Historical Tcl metadata parsers can treat the newline after a final bare
  processing-system cell name as part of that name. In generated Tcl fixtures,
  put a token delimiter or comment after names such as `ps7` (for example,
  `... ps7 ; # processing system`) so lookups target `ps7/IRQ_F2P`, not a name
  containing the trailing newline.
- `build.mk` and board Makefiles produce bitstreams/BSPs and are not portable
  repository-level prerequisites.

## Script and result guidance

`test.sh` must exercise one observable behavior repaired by the supplied patch and
must fail on the base state with an exact dynamic failure marker while passing on
the gold state with an exact dynamic pass marker. `regression.sh` must exercise a
small, distinct related invariant and pass on both states. Both scripts require
the contract shebang and `set -euo pipefail`, create their own temporary inputs,
and must complete within 1,200 seconds.

The executor owns checkout, preparation-image construction, gold patch
application, baseline restoration, and fresh-container execution. Record all
four stages (`base_test`, `base_regression`, `gold_test`, `gold_regression`) and
the preparation result in `result.json`. Follow the authoritative status, failure,
artifact, forbidden-operation, and acceptance definitions in
`skills/repo-template/references/case-validation-contract.md`.
