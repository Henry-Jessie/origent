# RustSBI Case-Configuration Addendum

This addendum applies only to `rustsbi/rustsbi`. Follow the common Case worker
prompt and `skills/repo-template/references/case-validation-contract.md`
for artifact ownership, status meanings, result fields, script restrictions, and
acceptance. Do not weaken those rules here.

## Repository Profiles

The template import is `harness.repos.rust.rustsbi:template`, and every profile
uses `/workspace/rustsbi` as its workdir.

- `legacy-platform` (`hwe-rustsbi-legacy-platform:v1`) covers the 2020
  `rustsbi/` plus `platform/{qemu,k210}` workspace. It provides
  `nightly-2020-09-25`, the historical RISC-V bare-metal targets, RISC-V GCC and
  binutils, QEMU, DTC, and LLVM objcopy exposed as `rust-objcopy`.
- `library-history` (`hwe-rustsbi-library-history:v1`) covers the library-centred
  history from 2022 through the pre-prototyper candidates in early 2025. It
  provides the README-compatible `nightly-2021-12-16` compiler
  (`c5ecc1570`) for early `#![feature(ptr_metadata)]` trees and Rust 1.85 for
  later stable library work, plus both historical RISC-V bare-metal targets.
- `prototyper` (`hwe-rustsbi-prototyper:v1`) covers candidates beginning with the
  2025 prototyper workspace. It provides `nightly-2025-04-22` and
  `nightly-2025-08-01`, their RISC-V targets and LLVM tools, QEMU **10.1.0**,
  DTC, RISC-V GCC/binutils, and host build tools. QEMU is built from the pinned
  upstream 10.1.0 source because recent AIA/IMSIC prototyper cases require the
  `virt,aia=aplic-imsic` machine capability that is absent from the distro QEMU.

Select from the base tree, not from PR number alone. The legacy profile has
top-level `platform/`; library-history has the library-oriented workspace but no
candidate-era prototyper tree; prototyper candidates contain `prototyper/` and a
nightly `rust-toolchain.toml`. Use the nightly named by that file when it is one
of the two supplied prototyper epochs.

## Build and Verification Routes

RustSBI is predominantly `no_std` Rust. Prefer a focused library test or a small
QEMU firmware/payload run that observes the changed SBI behavior. Useful starting
points include:

```bash
cargo test -p rustsbi --lib
cargo test -p <affected-library-package> --lib <focused-filter>
cargo test --workspace --no-run
cargo build --target riscv64imac-unknown-none-elf
cargo build --target riscv64gc-unknown-none-elf
qemu-system-riscv64 --version
```

For prototyper firmware cases, verify the prepared image reports QEMU 10.1.0 and
probe AIA/IMSIC support (for example, `qemu-system-riscv64 -machine
virt,aia=aplic-imsic,help`). Keep firmware runs bounded with `timeout` and require
an explicit guest marker; a QEMU startup error or timeout is an infrastructure or
task failure, not the intended behavioral signal.

Inspect the selected commit's workspace members and package names before choosing
a command. Recent prototyper history has repository QEMU helpers under
`.github/scripts/` and package-local build/run configuration under `prototyper/`;
reuse their compile, DTB, firmware, and timeout conventions when they exercise the
target behavior. For older firmware, run Cargo from `platform/qemu` or
`platform/k210` when its `.cargo/config.toml` supplies the target and linker
script. A compile-only check is suitable for regression support, but the target
test must dynamically observe the repaired behavior.

Self-contained tests may create a temporary Rust integration crate, unit-test
module, C/assembly supervisor payload, linker script, DTB, or QEMU input. Create
all such files inside the executing script under a temporary directory and remove
them through a trap. Do not persist auxiliary test sources in the artifact set.
When a private Rust item must be exercised, prefer a temporary crate or a
test-only copy/inclusion that executes the real API semantics; do not decide the
result by reading repository source.

## Historical Preparation Traps

- Candidate checkouts frequently have no usable lockfile. Resolve and fetch
  commit-compatible dependencies in `prepare_script`; tests must not install or
  prepare dependencies.
- The 2020 manifests use pre-release `embedded-hal 1.0.0-alpha.1`, old `nb`,
  `lazy_static`, `spin`, and historical `riscv`. Current unconstrained resolution
  can select manifests or APIs that Cargo 1.48 cannot consume. Pin compatible
  versions, vendor them with a modern supplied toolchain if needed, then build
  offline with `nightly-2020-09-25`.
- Early library trees require exactly the compiler lineage documented by their
  README. A nearby nightly is not interchangeable. Modern resolution may also
  need compatible `regex`, `memchr`, and `nb` pins before an offline historical
  build. Pin only packages actually present in the selected commit's resolved
  graph; a failed `cargo update -p` is a preparation error, not an optional pin.
  After a modern Cargo has fetched and vendored the compatible graph, remove its
  v4 `Cargo.lock` and let the README-pinned historical Cargo re-resolve from the
  complete vendor directory with `--offline`; do not pass that modern lockfile
  to the old Cargo under `--frozen` or `--locked`.
- Some lockless 2022 library manifests require the yanked `riscv 0.9.0` crate,
  which Cargo will not select while creating a new lockfile. This is
  commit-specific preparation, not a missing profile tool. In `prepare_script`,
  fetch that exact crate archive from crates.io, verify its registry checksum,
  unpack it into a case-owned directory, and temporarily patch `riscv` to that
  local path before resolving and vending the rest of the graph. Pin `nb 1.1.0`
  to `1.0.0` before vending because its newer namespaced-feature manifest is not
  accepted by the README-pinned 2021 Cargo. Keep this prepared dependency source
  available to the offline test containers.
- Keep the crates.io protocol consistent between preparation and validation.
  When a Rust 1.85 case prepares with the sparse index, export
  `CARGO_REGISTRIES_CRATES_IO_PROTOCOL=sparse` in both persisted scripts before
  using `--offline`; early nightly cases that prepare with the Git index must use
  that same Git-index cache during validation.
- Old platform manifests may contain a moving Git dependency on
  `rust-embedded/riscv`. Pin or vendor a revision compatible with the selected
  base date in the case-owned preparation rather than relying on the current Git
  head.
- Do not remove workspace members merely to make a target disappear. It is valid
  to isolate a library package during preparation only when the case tests that
  library and retains a meaningful related regression route.
- Recent prototyper builds use generated device trees, embedded payloads, linker
  scripts, and target-specific Cargo configuration. Put all generation and
  dependency setup in `prepare_script`, and preserve the repository's selected
  nightly.
- Some prototyper workspaces resolve the same package name and version from two
  different Git revisions (notably `serde-device-tree`). Do not run `cargo vendor`
  for such a workspace: Cargo rejects the duplicate name/version even though its
  normal Git checkout cache supports both sources. Fetch every target needed by
  validation during `prepare_script`, then use the prepared image's persistent
  `CARGO_HOME` with `CARGO_NET_OFFLINE=true` in `test.sh` and `regression.sh`.
- QEMU firmware runs must be bounded with `timeout`. Capture console output and
  require an unambiguous behavioral marker; a timeout, panic, unrelated compiler
  error, or QEMU startup failure is an error rather than the intended base
  failure.
- The Docker host and language-tool processes are shared by concurrent cases.
  Never signal, kill, or otherwise manage host `cargo`, `rustc`, `rustup`, Git,
  QEMU, Docker, BuildKit, or worker processes, even if one appears stalled. Let
  the case-owned executor enforce its configured timeout and inspect only
  case-owned logs and resources.

The repository template's profile-default preparation is only a readiness check.
Every case must supply a complete case-owned `prepare_script` appropriate to its
base commit. It must start with the required Bash prologue, must not apply or read
`gold.patch`, and must leave one prepared baseline usable by both persisted test
scripts.

## Case Validation

Write exactly one `test.sh` and one meaningfully distinct `regression.sh`, both
self-contained and using the contract's Bash prologue. Use the same script bytes
for all four fresh-container stages:

| Stage | State | Expected result |
|---|---|---|
| `base_test` | selected base | intended target failure |
| `base_regression` | selected base | pass |
| `gold_test` | base plus supplied gold patch | pass |
| `gold_regression` | base plus supplied gold patch | pass |

Run the supplied local executor once so it owns checkout, prepared-image rendering,
patch application, baseline restoration, and all four containers. The prepared
image must be case-owned and use the selected repository profile. Every validation
container must use host networking, `/workspace/rustsbi`, 8 CPUs, and 64 GiB.

Use the exact status definitions in the case-validation contract. In particular,
report `repo_template_needs_update` only for a durable capability missing from the
repository profile, `task_quality_issue` for a patch or behavioral task that cannot
support the required matrix, and `uncreatable` for external infrastructure that
prevents reliable validation. Generation output is not accepted until independent
local-Docker reverify reproduces the complete matrix.
