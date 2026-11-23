# Naja case-configuration guidance

Repository: `najaeda/naja` (language profile directory: `verilog`).  The
repository template exposes one validated profile:

| Profile | Base image | Repository image | Workdir |
| --- | --- | --- | --- |
| `ubuntu22-cmake-cxx20` | `ubuntu:22.04` + CMake 3.28.4 | `hwe-naja-ubuntu22-cmake-cxx20:v1` | `/workspace/naja` |

The profile is intentionally shared across the selected 2022--2026 history:
every candidate uses C++20 and CMake, while dependency gitlinks evolve from only
GoogleTest to `naja-verilog`, `cpptrace`, `naja-if`, and finally `slang`.  The
profile installs CMake 3.28.4 because the cpptrace pins in valid 2024+
commits use `DOWNLOAD_EXTRACT_TIMESTAMP`, which Ubuntu 22.04's CMake 3.22
cannot parse correctly.  The
prepared-image script must inspect the checked-out commit's `.gitmodules`, run
`git submodule sync` and `git submodule update --init --jobs 8` for the
top-level gitlinks when present, then configure and build that commit.  Do not
recursively initialize nested submodules by default: historical
`naja-verilog` pins contain a nested GoogleTest whose targets conflict with
Naja's top-level GoogleTest.  Do not assume that a
modern `src/nl` tree or the newer Python packaging exists in early `src/snl`
commits.

## Build and test surface

Naja's primary workflow is CMake + Ninja + CTest.  A robust preparation pattern
is:

```bash
#!/usr/bin/env bash
set -euo pipefail
cd /workspace/naja
if [[ -f .gitmodules ]]; then
  git submodule sync
  git submodule update --init --jobs 8
fi
rm -rf build
cmake -S . -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX=/opt/naja-install \
  -DBUILD_NAJA_PYTHON=OFF -DLONG_TESTS=OFF \
  -DBUILD_SPHINX_DOCUMENTATION=OFF -DBUILD_ONLY_DOC=OFF
cmake --build build --parallel 8
```

Run focused CTest targets from `build`, for example:

```bash
ctest --test-dir build --output-on-failure -R 'SNLVRLDumper|SNLVRLConstructor'
ctest --test-dir build --output-on-failure -R 'SNLCapNp|SNLCapnP'
ctest --test-dir build --output-on-failure -R 'SNLNetTest|SNLSVConstructor'
```

Useful behavioral areas represented by the candidates are Verilog/SystemVerilog
frontend construction, Verilog dumping and assign layout, SNL/NL net and term
connectivity, Cap'n Proto serialization, Liberty parsing, and Python-wrapper
APIs.  Tests are self-contained C++/CTest programs; external RTL regression
under `regress/sv` is optional and should only be used when the candidate's
change genuinely needs it.

## Historical traps

- 2022 commits use `src/snl`, CMake 3.18/3.19, Boost/LibXml2, and only the
  GoogleTest submodule.
- 2023--early-2024 commits add the `thirdparty/naja-verilog` submodule and
  retain `src/snl`.
- 2024--2025 commits migrate to `src/nl`, add `cpptrace`, `naja-if`, and the
  `najaeda` Python package.  Python is optional for C++ tests; do not require
  wheel packaging for a C++ behavioral case.
- 2026 SystemVerilog commits add the `slang` submodule and may add generated
  parser/preprocessor paths.  Build the checked-out commit after submodule
  initialization; never reuse a build directory from another commit.
- Submodules were not initialized in the normalized host clone.  Initialize
  the top-level gitlinks in the case-owned `prepare_script`, not in `test.sh`
  or `regression.sh`.  Do not add `--recursive` unless inspection proves a
  particular nested gitlink is required; recursive initialization of old
  `naja-verilog/thirdparty/googletest` causes duplicate CMake targets.
- Newer commits may populate dependencies such as `fmt` into `build/_deps` as
  real Git checkouts.  The repository template preserves those nested `.git`
  directories in the prepared image because CMake's generated update steps
  may need them when a patched tree is rebuilt.

## Case-owned scripts and validation

The worker must select `ubuntu22-cmake-cxx20`, provide a complete
commit-specific `prepare_script`, and let the local executor render/build a
case-owned prepared image from it.  Persist exactly `test.sh` and
`regression.sh` in `result.json`; each must begin with
`#!/usr/bin/env bash` and `set -euo pipefail`, create temporary stimuli
internally, run a real CTest/compile/simulation check, and use exit status as the
signal.  `test.sh` must fail on the unpatched base for the intended behavioral
bug and pass after `gold.patch`; `regression.sh` must be a distinct related
check that passes on both states.  Do not read patches, diffs, source text, or
task metadata to decide the result, and do not run checkout/reset/apply commands
from either test script.

Every stage uses a fresh local Docker container from the prepared image with
host networking, `/workspace/naja` as workdir, 8 CPUs, and 64 GiB memory.  The
required matrix is `base_test` (intended fail), `base_regression` (pass),
`gold_test` (pass), and `gold_regression` (pass).  Include parseable
`HWE_BENCH_RESULTS_START`/`HWE_BENCH_RESULTS_END` markers when practical.

Use the status meanings and complete result schema in
[`references/case-validation-contract.md`](../../skills/repo-template/references/case-validation-contract.md).
In particular, classify missing historical dependencies as
`repo_template_needs_update`, an unrepairable sourced task as
`task_quality_issue`, and external resource failures as `uncreatable`; do not
call an unrelated compilation error an intended behavioral failure.
