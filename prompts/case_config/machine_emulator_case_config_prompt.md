# cartesi/machine-emulator Case Guidance

Use this addendum with the common HWE Case-Configuration prompt and the
authoritative case-validation contract. The repository uses GNU Make rather than
CMake as its primary build and test interface. All commands run from
`/workspace/machine-emulator`.

## Profiles and selection

Select exactly one profile from the supplied repository template. The candidate
set has four verified dependency/toolchain epochs:

- `legacy-grpc-cxx17` (`hwe-machine-emulator-legacy-grpc-cxx17:v1`): PRs 76,
  77, 79, 82, 84, 95, 111, 129, 140, 143, 148, and 161. These bases use C++17,
  the Cartesi RISC-V toolchain, and the pre-removal gRPC layout. The earliest base
  uses Lua 5.3; the remaining bases use Lua 5.4. Tests live under `src/tests` until
  the late-2023 move to `tests/`.
- `bookworm-cxx17` (`hwe-machine-emulator-bookworm-cxx17:v1`): PRs 181, 195,
  204, 254, and 259. These bases use GNU C++17, Lua 5.4, Boost 1.81, Cartesi
  toolchain releases 0.16/0.17, and the reorganized `tests/` tree. gRPC exists at
  PR 181's base and is removed before PR 195.
- `bookworm-gcc12-cxx20`
  (`hwe-machine-emulator-bookworm-gcc12-cxx20:v1`): PRs 291, 301, and 325.
  These bases use Debian Bookworm, GNU C++20, GCC 12 RISC-V cross tools, Boost
  1.81, and Lua 5.4.
- `trixie-gcc14-cxx23` (`hwe-machine-emulator-trixie-gcc14-cxx23:v1`): PRs
  336, 342, 357, and 360. These bases use Debian Trixie, GNU C++23, GCC 14
  RISC-V cross tools, Boost 1.83, and Lua 5.4.

Do not select by current `main`; select by the supplied base SHA and this candidate
mapping. The template fetches PR 111's head solely to retain its otherwise
unreachable selected base parent. It initializes the submodules declared by the
selected commit before running the case-owned preparation script.

## Build and preparation

The case-owned `prepare_script` must be a complete, single-pass preparation for
the selected commit. It should install or download commit-specific test fixtures,
generate required C/C++ sources, and build the exact library or executable needed
by both scripts. Do not defer downloads, dependency setup, code generation, or a
first full compilation to `test.sh` or `regression.sh`.

Useful Make entry points vary by epoch:

- `make -j8 -C src <target>` builds focused host libraries and executables in all
  epochs. `hash`, `c-api`, `luacartesi`, and individual executable targets are
  often cheaper than the full repository build.
- Before the test-tree move, Lua and C API tests are under `src/`; common focused
  invocations include `make -C src test-hash`, a filtered
  `src/cartesi-machine-tests.lua` run, or `src/tests/test-machine-c-api` after its
  target is built.
- After the move, use focused targets under `tests/Makefile`, such as
  `build-tests-misc`, `test-c-api`, `test-machine`, `test-uarch`,
  `test-uarch-rv64ui`, `test-jsonrpc`, and, in recent bases, `test-evmu`.
  Inspect the selected Makefile because not every target exists in every base.
- `make env` prints the epoch-specific `LD_LIBRARY_PATH`, Lua path, and executable
  path exports. Evaluate it in the shell that runs a repository-built binary when
  required.
- In the reorganized C++17 epoch, run `make -j8 dep` before building
  `cartesi.so` or other targets that include `json-util.h`; this materializes the
  commit-declared `third-party/downloads/json.hpp`. A missing file from
  `third-party/dependencies` is an incomplete case-owned preparation script, not
  evidence that the repository profile lacks a system dependency.
- For early JSON-RPC-only probes, the system `protoc` and `grpc_cpp_plugin` can be
  linked into the epoch-specific `build/<os>_<arch>/bin` directory after the
  Mongoose download target is prepared. Build the full historical gRPC dependency
  only when the selected behavior actually exercises gRPC.
- Full machine/Lua suites may require artifacts named by `tests/dependencies` and
  `tests/dependencies.sha256` (or the older workflow variables). Download those in
  preparation only when the focused behavioral test actually requires them.

Prefer a small native C++ driver linked to the repository library, an existing
filtered Lua runner, the focused C API binary, or a focused RISC-V/uarch target.
The test scripts may create temporary C++ or Lua drivers internally, but expensive
repository compilation belongs in preparation. Use `make -j8`; do not use more
than the case container's 8 CPUs.

Useful isolation techniques include dynamically loading an exported C API symbol,
constructing a small derived test device plus an in-memory
`i_device_state_access` to exercise VirtIO queue/MMIO behavior, and using Lua
`package.preload` to provide only the minimal native-module function needed by a
pure Lua codec test. Each technique must still execute the affected behavior; it
must not reduce the decision to header/source inspection. For uarch reset behavior,
a machine with RAM and the embedded uarch image is sufficient for focused
write/hash/reset sequences and does not require a guest Linux image.

## Historical traps

- Lua changed from 5.3 to 5.4 immediately after PR 76's base. Use the explicit
  interpreter and `pkg-config` name present in the selected `src/Makefile`.
- gRPC and `lib/grpc-interfaces` are required by early full builds but were removed
  in February 2024. Do not force gRPC preparation onto later bases.
- Tests moved from `src/tests` to `tests/` in late 2023. Test data also changed
  from workflow-versioned kernel/rootfs assets to `tests/dependencies` plus
  checksums.
- The cross compiler changed from `riscv64-cartesi-linux-gnu-*` in Cartesi
  toolchain images to Debian's `riscv64-linux-gnu-*` for Linux test programs plus
  `riscv64-unknown-elf-*` for bare-metal uarch programs.
- The host language standard moves from C++17 to C++20 and then C++23. Do not
  compensate for a wrong profile with ad-hoc compiler installation.
- Some full builds generate pristine uarch state and interpreter tables. Build the
  prerequisite target during preparation rather than hiding generation in either
  validation script.
- Networked VirtIO, JSON-RPC, and fork behavior can be tested locally, but avoid
  privileged devices, background services that escape the script, and reliance on
  external servers. Keep service lifecycle inside one script invocation.

## Test and regression scripts

Both scripts must be self-contained Bash programs with the contract-required
header. They must dynamically compile or execute behavior and use exit status as
the primary signal. Temporary drivers, inputs, sockets, images, logs, and Lua files
must be created under a temporary directory and removed by a trap. Do not inspect
source text or repository diffs to decide the result.

`test.sh` must isolate one observable behavior changed by the gold patch and emit
unambiguous failure/pass signatures. `regression.sh` must exercise a distinct but
closely related invariant, such as an unaffected API path, neighboring instruction,
alternate valid configuration, or no-interrupt/no-mutation case. Avoid broad full
suites once the four-stage signal is established.

The required matrix is base test fail, base regression pass, gold test pass, and
gold regression pass. Each stage runs in a fresh case-owned local Docker container
from the same prepared image with host networking, 8 CPUs, 64 GiB memory, and
workdir `/workspace/machine-emulator`. Follow the status definitions, failure
classification, artifact ownership, schema, and acceptance policy in
`skills/repo-template/references/case-validation-contract.md` exactly.
