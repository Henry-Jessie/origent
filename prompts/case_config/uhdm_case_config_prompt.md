# UHDM Case-Configuration Addendum

This addendum applies only to chipsalliance/UHDM. The common case prompt and
skills/repo-template/references/case-validation-contract.md remain
authoritative for artifact ownership, script restrictions, result fields, status
definitions, acceptance, and independent reverify.

## Repository Profile

Use the existing profile explicitly:

~~~text
profile: gcc12-cmake-make
repository image: hwe-uhdm-gcc12-cmake-make:v1
workdir: /workspace/uhdm
template: harness.repos.cpp.uhdm:template
~~~

The candidate pool contains 168 rows and 166 unique base commits from December
2019 through May 2026. Three rows predate CMake and use the Tcl/Make flow. Of the
remaining rows, 165 contain CMake, 162 contain the Cap'n Proto and GoogleTest
gitlinks, and 130 use the Python model generator. GCC 12 plus the profile's CMake,
GNU Make, Tcl, Python, SWIG, and pinned submodule support has been directly validated
on old, middle, and recent commits, so no case-local profile invention or epoch
guessing is needed.

## Build and Preparation Layouts

The repository has these historical layouts:

- Earliest commits have Makefile and model_gen.tcl. make -j8 generates the API,
  builds unittest, and runs it.
- CMake-era commits use an out-of-tree build/, generally via the top-level
  Makefile wrapper or direct CMake. Tests are CTest/GoogleTest binaries under
  build/bin.
- CMake commits with .gitmodules require the exact third_party/capnproto and
  third_party/googletest gitlinks.
- Later commits generate build/generated/uhdm and build/generated/src from
  model/*.yaml, templates/*, and scripts/*.py.
- Recent commits require CMake 3.20; the profile supplies CMake 3.22.1.

The profile installs /usr/local/bin/hwe-uhdm-prepare. A complete case-owned
prepare_script may call this helper after checkout; it conditionally initializes
submodules, removes stale build/ and dbuild/, configures with GCC 12 and Unix
Makefiles, builds with eight jobs, and runs the repository baseline tests serially.
Historical tests share fixed files under `/tmp`, so do not parallelize the baseline
CTest suite. Do not initialize submodules on commits without .gitmodules.

If a case needs narrower preparation, reproduce the same responsibilities
explicitly. A typical CMake preparation is:

~~~bash
if [[ -f .gitmodules ]]; then
  git submodule sync --recursive
  git submodule update --init --recursive
fi
rm -rf build dbuild
cmake -S . -B build -G "Unix Makefiles" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=gcc-12 \
  -DCMAKE_CXX_COMPILER=g++-12 \
  -DUHDM_BUILD_TESTS=ON
cmake --build build --target uhdm -- -j8
ctest --test-dir build --output-on-failure
~~~

Preparation must remain complete for the selected commit. Keep it out of test.sh
and regression.sh except for incremental recompilation needed after the executor
applies the gold patch.

## Focused Dynamic Verification

Prefer a small self-contained C++ harness that constructs UHDM objects through
Serializer, calls the repaired listener/evaluator/utility API, prints a precise
behavioral marker, and exits nonzero when the behavior is wrong. Useful include
and library locations in CMake epochs are:

UHDM's typed accessors follow the generated class hierarchy. In particular,
ExprEval::reduceExpr returns expr*. Before calling constant-only methods such as
VpiConstType() or VpiValue(), downcast the returned object with
any_cast<const constant*> (or any_cast<constant*>) and validate the downcast.
Do not call subtype-only methods through expr*.

~~~text
build/generated
include
third_party/capnproto/c++/src
build/lib/libuhdm.a
build/third_party/capnproto/c++/src/capnp/libcapnp.a
build/third_party/capnproto/c++/src/kj/libkj.a
~~~

Typical focused commands include:

~~~bash
cmake --build build --target uhdm -- -j8
ctest --test-dir build --show-only
ctest --test-dir build -R '<one-related-test-regex>' --output-on-failure
g++-12 -std=c++17 -Ibuild/generated -Iinclude <temporary-harness.cpp> \
  build/lib/libuhdm.a \
  build/third_party/capnproto/c++/src/capnp/libcapnp.a \
  build/third_party/capnproto/c++/src/kj/libkj.a -pthread -o <temporary-binary>
~~~

For narrow standalone utilities, compiling the relevant implementation together
with a temporary harness can be more proportional than relinking all of UHDM.
The harness and binary must be created under a temporary directory by the script
and removed on exit.

For the earliest Make-only layout, ./unittest is a usable smoke/regression entry
point. A case-specific temporary harness may also compile against the generated
headers/ and src/ files. Do not assume modern build/generated paths exist in that
epoch.

## Generated-Source and Incremental-Build Trap

Many candidate patches change templates/*.cpp, generator scripts, or model YAML,
while the compiled code lives under build/generated/src. The prepared image is
built before gold.patch is applied. Therefore, merely running an already-built
binary after patch application can test stale code.

After a template/model patch, run the relevant generator target and make the
affected generated source newer before relinking the focused target. For example,
after identifying the affected generated source during case analysis:

~~~bash
cmake --build build --target GenerateCode -- -j8
touch build/generated/src/<affected-generated-source>.cpp
cmake --build build --target uhdm -- -j8
~~~

Use the same rebuild steps in both test.sh executions; never detect patch state,
read gold.patch, or inspect source text to decide the result. The target signal
must come from the executed harness. In Tcl/Make epochs, make clean && make -j8 is
the corresponding regeneration route when a generated file must change.

Other historical traps:

- Early CMake files use literal wildcard dependencies such as `../model/*.yaml`;
  Ninja rejects them as missing files. Use Unix Makefiles for every selected CMake
  epoch.
- Historical CTest registrations reuse fixed files under `/tmp` and sometimes
  register both discovered tests and whole binaries. Run the baseline suite
  serially.
- CMake and generated-header locations differ across commits; inspect the selected
  base before writing commands.
- The pinned Cap'n Proto revisions emit many GCC 12 warnings. Warnings alone are
  not a target failure.
- The full CTest suite is fast after compilation but is too broad for most target
  checks. Use one related test or a focused harness, and keep the regression
  behavior distinct from the target.
- All candidate rows have has_test_patch == false; do not mistake the absence of
  an upstream test patch for evidence that the behavior is untestable.
- Do not use static source or diff inspection as the PASS/FAIL oracle.

## Required Case Shape

Write a complete case-owned prepare_script, plus exactly two persisted,
self-contained scripts:

~~~text
test.sh
regression.sh
~~~

Each must begin with:

~~~bash
#!/usr/bin/env bash
set -euo pipefail
~~~

test.sh must execute the repaired behavior and expose exact base-failure and
gold-pass signatures. regression.sh must execute distinct related behavior and
pass on both states. Temporary source, stimuli, and binaries must be created
inside the scripts; do not persist auxiliary test files.

The local executor owns checkout, prepared-image rendering, patch application,
baseline restoration, and four fresh validation containers:

| Stage | Expected |
|---|---|
| base_test | intended target failure |
| base_regression | pass |
| gold_test | pass |
| gold_regression | pass |

Use the case-owned prepared image and local_docker runtime. Every validation
container must use host networking, /workspace/uhdm, 8 CPU, and 64 GiB memory.
Use success only when the executor reports the required matrix and accepted is
true. For all failure classification and status meanings, including
task_quality_issue, uncreatable, and repo_template_needs_update, refer directly
to skills/repo-template/references/case-validation-contract.md.
