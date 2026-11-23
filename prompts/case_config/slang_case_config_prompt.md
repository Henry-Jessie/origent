# MikePopoloski/slang Case-Configuration Addendum

This addendum supplements `common_case_config_prompt.md` for one Slang case.
The authoritative artifact, status, result-schema, and acceptance rules remain in
`skills/repo-template/references/case-validation-contract.md`.

## Repository profiles

The repository template is `harness.repos.cpp.slang:template`. Always select one
of these explicit profiles:

- `legacy-gcc9` uses repository image `hwe-slang-legacy-gcc9:v1`, Ubuntu 20.04,
  GCC/G++ 9.4, CMake 3.16, and Ninja 1.10. Select it for the 2017 Make/C++1z
  layout and the CMake/C++17 layouts through 2022. Candidate evidence includes
  42 Make-era rows in 2017, 17 vendored CMake rows in 2020-2021, and nine 2022
  rows, three of which use Git submodules.
- `modern-gcc12` uses repository image `hwe-slang-modern-gcc12:v1`, Ubuntu
  22.04, GCC/G++ 12.3, pinned CMake 3.31.10, and Ninja 1.10. Select it when the
  base CMake file requests C++20 (all selected candidates from 2023 onward).
  This profile also satisfies the CMake 3.28 minimum introduced in May 2026.

Both profiles use workdir `/workspace/slang`. Do not invent a third profile or
select by PR number alone. Inspect the base layout supplied in the case: absence
of `CMakeLists.txt` identifies the Make epoch; otherwise the
`CMAKE_CXX_STANDARD` value is the durable profile boundary.

## Build and preparation

The template checks out the requested commit, initializes submodules only when
that commit contains `.gitmodules`, flattens any initialized submodules, creates
the source snapshot, and gives the snapshot a `v0.0` tag required by historical
`cmake/gitversion.cmake` variants. Do not checkout, reset, apply the gold patch,
or initialize submodules in `prepare_script`.

`prepare_script` must be complete for the selected commit and for both tests.
Use at most eight build jobs. Useful epoch-specific patterns are:

### 2017 Make layout

The Makefile lives at `build/linux/Makefile`; the main outputs are
`bin/linux/libslang.a`, `bin/linux/unittests`, and `bin/linux/filetests`. Before
building with GCC 9, remove the obsolete pre-standard headers
`build/linux/optional` and `build/linux/variant`; otherwise they shadow GCC's
standard C++17 headers and redefine `std::in_place_t`.

```bash
rm -rf build/linux/obj bin/linux
rm -f build/linux/optional build/linux/variant
make -C build/linux -j8 CXX="$CXX"
```

There is no general-purpose `slang` command-line executable in this layout.
For focused lexer/parser/semantic behavior, a test may generate a small C++
probe, compile it against `bin/linux/libslang.a` with the repository headers,
and execute it. It may also invoke a focused Catch test when the needed test is
already present in the base tree.

### CMake layouts

Use an out-of-tree Ninja build. Keep FetchContent outside the repository
snapshot so dependency Git repositories do not become embedded Git links.
Disable Python bindings and mimalloc unless the target behavior specifically
requires them.

```bash
rm -rf build /opt/slang-fetchcontent
cmake -S . -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CXX_COMPILER="$CXX" \
  -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
  -DFETCHCONTENT_BASE_DIR=/opt/slang-fetchcontent \
  -DSLANG_INCLUDE_TESTS=ON \
  -DSLANG_INCLUDE_TOOLS=ON \
  -DSLANG_INCLUDE_PYLIB=OFF \
  -DSLANG_USE_MIMALLOC=OFF
cmake --build build --target unittests -- -j8
```

Unknown CMake options on an older commit are benign warnings. Build any
additional case-relevant executable or tool during preparation, for example
`cmake --build build --target slang -- -j8` for `build/bin/slang`. Generated
diagnostics and syntax sources are CMake dependencies; tests should use an
incremental `cmake --build` before execution when the gold patch can touch
their generator inputs or C++ sources.

## Focused dynamic verification

Prefer a narrow executable signal over a broad suite:

- Run `build/bin/slang` on temporary `.sv`, `.v`, file-list, include, or library
  inputs created inside the script. Check command status plus a precise emitted
  diagnostic, success marker, macro dump, JSON result, or other runtime output.
- Run `build/bin/unittests "<exact Catch test name or tag>"` for CMake epochs,
  or `bin/linux/unittests "<filter>"` for the 2017 layout, when a focused test
  already present at the base commit observes the behavior.
- For public C++ API changes, generate and compile a temporary client against
  the prepared library, then execute it. The client must observe runtime API
  behavior; it cannot inspect repository source text.
- Tool-specific changes can build and run `slang-tidy`, `slang-netlist`,
  `slang-reflect`, or their focused test target. Confirm target names with
  `cmake --build build --target help` because tool layouts changed over time.

Useful related regression signals include successful compilation of a nearby
valid SystemVerilog construct, a focused existing unit test, or the same
compiler path with a standards-compliant neighboring input. Do not use the full
unit suite when one focused test or compiler invocation is sufficient.

## Historical traps

- From July through mid-September 2022, Catch2, fmt, pybind11, and xxHash are
  Git submodules. The template owns their initialization before it removes the
  upstream `.git`; `prepare_script` must simply consume the flattened files.
- From September 2022 onward, dependencies increasingly use CMake
  FetchContent. Network fetching belongs in preparation, never in `test.sh` or
  `regression.sh`.
- Test paths changed from `tests/unit_tests` to `tests/unittests`, and source
  namespaces/directories changed substantially. Inspect the selected base
  rather than assuming the current tree layout.
- Catch command-line behavior differs across bundled Catch versions. Confirm a
  filter with `--list-tests` before relying on it.
- Slang is a compiler and elaborator, not an HDL simulator. A real Slang
  compile, elaboration, preprocessor run, unit-test execution, or linked API
  client is an appropriate dynamic signal; do not add an unrelated simulator.
- Do not read source files, diffs, or Git state in either persisted test script
  to decide pass or fail. Do not persist temporary stimulus files.

## Required validation result

Write self-contained `test.sh` and `regression.sh`, each beginning with
`#!/usr/bin/env bash` and `set -euo pipefail`. Each must create and clean its own
temporary inputs and use execution status as the primary signal. The target
test must fail only with its intended behavioral signature on the base and pass
with its intended pass signature on gold; the related regression must pass on
both states.

The local executor owns the case image, baseline restoration, patch
application, and four fresh containers. Every container must use host
networking, `/workspace/slang`, 8 CPUs, and 64 GiB. Do not rerun Docker stages
manually around the executor. Interpret `success`, `task_quality_issue`,
`uncreatable`, and `repo_template_needs_update` exactly as defined in
`skills/repo-template/references/case-validation-contract.md`.
