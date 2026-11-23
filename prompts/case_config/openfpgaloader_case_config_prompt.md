# openFPGALoader Case-Configuration Addendum

This addendum supplements `prompts/case_config/common_case_config_prompt.md` for
`trabucayre/openFPGALoader`. The common prompt and
`skills/repo-template/references/case-validation-contract.md` remain
authoritative for artifact ownership, script rules, result fields, status meanings,
the four-stage matrix, and acceptance.

## Repository Profile

Use the repository template import
`harness.repos.cpp.openfpgaloader:template` and select the explicit profile
`cmake-ninja`.

- Repository-level image: `hwe-openfpgaloader-cmake-ninja:v1`
- Base distribution: Ubuntu 22.04
- Workdir: `/workspace/openfpgaloader`
- Toolchain: GCC/G++ 11, CMake 3.22, Ninja 1.10, Python 3.10
- Native dependencies: libftdi1, libusb 1.0, libudev, libgpiod, hidapi, and zlib

The selected candidates cover February 2021 through May 2026. Their CMake minimum
rose from 3.0 to 3.10 and their language mode from C++11 to C++17, but every selected
base builds with this one toolchain/dependency profile. The repository has no
required submodules or pinned external package manager.

## Preparation

The case-owned `prepare_script` must start with the required strict Bash prologue,
run after the executor checks out `base_sha`, and completely prepare that exact
revision. A normal preparation pattern is:

```bash
rm -rf build
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo
cmake --build build --parallel 8
test -x build/openFPGALoader
```

Adjust CMake options only when the target code is conditionally compiled. Do not
disable the backend whose behavior is under test. Keep checkout, patching, tests,
and pass/fail decisions out of `prepare_script`. No submodule initialization is
needed for the admitted history.

Always remove a stale build directory before reconfiguration. The source list and
optional cable/vendor definitions changed repeatedly, so reusing a CMake cache from
another base can produce a false build or omit the target code.

## Focused Dynamic Verification

The upstream repository has CI build/install smoke checks but no general CTest unit
suite. Prefer a small hardware-free dynamic path tailored to the changed behavior:

- Run `build/openFPGALoader --help`, `--list-cables`, `--list-boards`, or another
  real CLI operation when the behavior is exposed through option parsing or runtime
  registration.
- For parser or bitstream changes, have the test script create a minimal temporary
  input and compile/run a focused C++ driver against the relevant repository
  implementation files.
- For SPI, JTAG, USB, or cable logic, implement the smallest in-memory fake of the
  repository interface and assert the observed command bytes, address width, state
  transitions, or return values. Do not require physical FPGA or programmer
  hardware.
- For socket protocols, start a temporary loopback peer inside the script and check
  the real transmitted/received protocol stream. Use bounded waits and clean up the
  peer with a trap.

Direct `g++` harness builds may use `-Isrc` and the revision's own C++ standard.
Link the production `.cpp` files that implement the behavior plus their actual
support objects; do not copy the production algorithm into the harness. A complete
repository CMake build remains useful as a preparation/regression check, but a
compile-only assertion is not sufficient when a focused runtime observation is
available.

Both persisted scripts must be self-contained. Create fixtures, mock sources, and
build outputs beneath a fresh temporary directory at runtime and remove them with a
trap. Use execution output and exit status—not repository source text, Git state, or
the patch—to decide the result. Emit exact, stable target signatures, preferably
inside the standard HWE marker block.

## Regression Choice and Historical Traps

Choose a related invariant that is independent of the repaired behavior: an
existing low-address command beside a new address mode, an established cable beside
a changed registry entry, a pre-existing parser payload property beside new header
metadata, or an existing protocol operation beside a new one. Do not make
`regression.sh` a renamed target test or a broad duplicate build.

Be aware of these repository-specific traps:

- Many changes concern physical programming, but the validation signal must be
  reproducible without `/dev` passthrough or attached hardware.
- Optional features are controlled by CMake definitions and discovered libraries;
  confirm the configure log says the relevant backend is enabled.
- Older revisions use C++ variable-length arrays as a GNU extension; use the
  revision's CMake build or `-std=gnu++11` for focused legacy harnesses.
- `openFPGALoader --detect` may fail when no hardware is attached and is not a
  useful target signal by itself.
- Generated/compressed `spiOverJtag` assets can appear in the default build. Keep
  tests focused unless those assets are the repaired behavior.
- Some historical patches carry trailing whitespace. Patch warnings alone are not
  failures; patch application or runtime behavior determines the outcome.

## Validation and Status

Invoke `scripts/run_hwe_case_local.py` exactly once for the generated case and let it
own the case image, patch application, and four fresh containers. Each container
must use local Docker with host networking, `8 CPU`, `64Gi` memory, and workdir
`/workspace/openfpgaloader`.

The required matrix is base target fail with the intended signature, base regression
pass, gold target pass with the intended signature, and gold regression pass. Use
the status definitions and failure-stage enums exactly as specified in
`skills/repo-template/references/case-validation-contract.md`; do not
reinterpret an unrelated compile, dependency, hardware, or infrastructure error as
an intended base failure.
