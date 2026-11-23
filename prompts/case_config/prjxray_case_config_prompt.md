# prjxray case-configuration guidance

Use the single repository profile `py36-gcc8-cmake` from
`harness/repos/python/prjxray.py`. Its repository-level image is
`hwe-prjxray-py36-gcc8-cmake:v1` and its workdir is `/workspace/prjxray`.
The image provides Python 3.6.15, GCC/G++ 8.3, CMake 3.13, Ninja, bison/flex,
Icarus Verilog, Verilator, and the system libraries needed by the C++14 tools.
The image starts from the full-history `f4pga/prjxray` clone. Submodules are
initialized by preparation only when the checked-out commit declares them.

## History and profile selection

Candidates span December 2017 through March 2021. The durable build invariant is
the CMake C++14 library/tools tree plus Python utility scripts. Early commits
(2017--2018) have no Python packaging manifest; 2018--2019 commits add
`requirements.txt`, virtualenv support, FASM and python-sdf-timing submodules;
2020 onward adds `setup.py`, editable installation, extra tools, and additional
submodules. Select `py36-gcc8-cmake` for every epoch. Do not create another case
profile. The default profile preparation initializes the declared submodules,
creates `env` when `requirements.txt` exists, installs its dependencies, and
builds `build/` with CMake/Ninja. For old manifests, use the repository's Python
3.6-compatible pins; do not require Vivado.

One transition-era trap is important: some 2019 commits declare
`third_party/fasm` but omit it from `requirements.txt`. After initializing that
submodule and installing the manifest, make its legacy single-file `fasm.py`
importable with a virtualenv `.pth` entry when `import fasm` still fails. Use an
editable install only when that submodule revision has `setup.py` or
`pyproject.toml`; later manifests already contain the editable local
requirement.

The historical CMake files enable `-Werror`. Bundled old yaml-cpp emits GCC
8 `maybe-uninitialized` and prjxray catches `YAML::Exception` by value. Include
`-DCMAKE_CXX_FLAGS='-Wno-maybe-uninitialized -Wno-error=maybe-uninitialized -Wno-error=catch-value'`
in case-owned CMake preparation when needed. Keep this and all dependency setup
in `prepare_script`, never in either test script.

## Useful verification routes

Prefer focused software-driven checks tied to the changed behavior:

* C++ library/tool changes: configure with `cmake -S . -B build -G Ninja
  -DPRJXRAY_BUILD_TESTING=ON` (including the warning flags above), build with
  `cmake --build build --parallel 2`, and run a narrow `build/lib/*_test` binary
  or `ctest --test-dir build --output-on-failure -R <name>`.
* Python utility/library changes: activate `env/bin/activate` when present and
  run a focused `pytest`/`py.test` module or a short Python program that imports
  the affected API and exercises representative FASM/bitstream data. For
  pre-package commits use `PYTHONPATH=.` and the checked-out `prjxray` tree.
* Tool changes: invoke the built executable on a small temporary input and
  inspect its structured output or exit status. Keep all temporary input inside
  `test.sh` or `regression.sh`.

Most fuzzer and database-generation targets invoke Xilinx Vivado and/or require
large external databases. Those routes are not available in this image and are
not credible case tests; classify such a sourced task as `uncreatable` or
`task_quality_issue` with evidence rather than making a static assertion.

## Case-owned scripts and preparation

`prepare_script` must checkout-independent setup only: initialize required
submodules, create a virtualenv, install dependencies, configure/build C++, and
leave a deterministic prepared baseline. It must not read or apply `gold.patch`
or choose pass/fail. `test.sh` must dynamically demonstrate one behavior that
fails on base and passes after the patch; `regression.sh` must exercise a related
invariant that passes in both states. Both scripts must create their own
temporary inputs, use `#!/usr/bin/env bash` with `set -euo pipefail`, avoid git
or patch/reset operations, and finish within 1,200 seconds.

The executor runs each stage in a fresh local-Docker container from the
case-owned prepared image, with host networking, 8 CPUs, 64 GiB memory, a
2,048-PID limit, and `/workspace/prjxray` as workdir. The required matrix is:

| stage | state | expected |
| --- | --- | --- |
| `base_test` | base only | intended target failure |
| `base_regression` | base only | pass |
| `gold_test` | base + `gold.patch` | intended target pass |
| `gold_regression` | base + `gold.patch` | pass |

Use the status definitions and result schema in
`skills/repo-template/references/case-validation-contract.md`.
Record exact dynamic failure/pass signatures and retain all executor logs.
