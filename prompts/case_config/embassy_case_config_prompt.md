# Embassy Case-Configuration Addendum

Use this addendum together with
skills/repo-template/references/case-validation-contract.md.
The contract owns artifact ownership, script restrictions, the four-container
matrix, result fields, status meanings, and acceptance.

## Repository Profile

Repository: embassy-rs/embassy

Template: harness.repos.rust.embassy:template

Workdir: /workspace/embassy

Use the single rustup-history profile for all selected commits:

- repository image: hwe-embassy-rustup-history:v1
- base system: Debian Bookworm from the official Rust image
- toolchain selection: the checked-out rust-toolchain.toml or rust-toolchain
  file is authoritative
- pre-toolchain-file fallback: nightly-2021-05-07
- native tools include GCC/G++, CMake, Ninja, Python, libudev/libusb headers,
  and ARM GNU Embedded GCC/binutils

The 690 selected rows contain 634 unique base commits from 2021-01-16 through
2026-05-27. They include 48 repository-pinned Rust configurations, ranging
from old nightlies through stable Rust 1.92. Rustup installs the exact
checked-out pin, so these pins do not require separate repository images. The
image also seeds the official crates.io git index for old Cargo releases and
uses the sparse registry protocol when the selected Cargo supports it.

## Complete Case Preparation

A case-owned prepare_script replaces the profile default completely. It must
repeat all setup needed by both persisted test scripts:

1. Confirm the relevant crate manifest and repository toolchain file.
2. For a pre-pin commit, run:

       rustup override set "$EMBASSY_PRE_PIN_TOOLCHAIN"

3. Print rustup show active-toolchain, rustc --version, and cargo --version so
   the preparation log records the actual compiler.
4. Resolve dependencies for the narrow affected crate, not the whole
   repository.
5. Build the library or compile its tests with cargo test --no-run (or a
   narrower credible target) so later fresh containers do not perform initial
   dependency setup.

Nightly-era repositories usually have no committed lockfile. Before compiling,
prefer:

    cargo generate-lockfile --manifest-path <crate>/Cargo.toml -Z minimal-versions

This avoids selecting present-day transitive crates whose MSRV exceeds the
historical nightly. Stable-era Cargo can normally resolve the latest
MSRV-compatible versions and should use an ordinary generated lockfile when
one is needed. Keep every generated lockfile and dependency adjustment in the
prepared snapshot; do not put dependency installation in test.sh or
regression.sh.

Many historical revisions do not have a root Cargo workspace. Invoke Cargo
with an explicit crate manifest, such as:

    embassy-sync/Cargo.toml
    embassy-boot/Cargo.toml
    embassy-boot/boot/Cargo.toml
    embassy-futures/Cargo.toml
    embassy-time/Cargo.toml
    embassy-net/Cargo.toml
    embassy-usb/Cargo.toml

Inspect the checked-out tree because crate paths changed over time. Do not
initialize all submodules. Initialize a specific historical data submodule
only when the chosen compile or dynamic test actually requires it.

## Historical Dependency Traps

- The 14 earliest selected rows predate rust-toolchain.toml. Use the
  preinstalled May 2021 nightly fallback unless the case demonstrates a
  narrower compiler requirement.
- Some 2021 manifests track Git dependencies without a revision. Their current
  default branches are not compatible with the historical Cargo. A case that
  needs such a crate must pin the dependency to a revision or tag from the
  base-commit epoch in prepare_script; do not encode that PR-specific pin in
  either test script.
- Old manifests can name versions that crates.io later yanked, notably
  atomic-polyfill 0.1.x. A reliable case-owned lock, vendor, or substitution
  must preserve the target semantics. If the target cannot be reconstructed
  without guessing or materially rewriting it, use task_quality_issue.
- Pinned nightlies with unlocked dependencies can resolve present-day crates
  above their MSRV. Generate a nightly minimal-version lock before the first
  build.
- Avoid repository-wide ci.sh, HIL, teleprobe, probe-rs flashing, and
  physical-board tests. They are not available in local validation.
- Do not assume the modern root layout, feature names, or edition applies to
  an old commit.

These are case preparation or task-quality issues unless evidence shows that a
durable system tool or compiler is missing from the repository image.

## Dynamic Verification Guidance

Prefer a host-executable unit or integration test for pure Rust behavior in
embassy-sync, embassy-futures, bootloader memory-flash models, time arithmetic,
protocol state machines, descriptor generation, or other hardware-independent
logic. Useful focused patterns include:

    cargo test --manifest-path embassy-sync/Cargo.toml --lib <filter> -- --nocapture
    cargo test --manifest-path embassy-boot/Cargo.toml --lib <filter> -- --nocapture
    cargo test --manifest-path embassy-boot/boot/Cargo.toml --lib <filter> -- --nocapture

The gold patch often adds an in-module test that does not exist on the base
state. Do not use a filtered invocation that silently runs zero tests on base.
The same test.sh bytes must run on both states. Create a temporary crate,
integration harness, mock driver, or compile probe inside the script and make
it exercise the public behavior or type contract on both states.

For a public API or trait-contract repair, a focused Rust compilation can be
the dynamic signal when the defect itself is “valid client code does not
compile” or “invalid or unsound client code compiles.” Require a specific
diagnostic or explicit marker so an unrelated build failure is error, not the
intended base fail. Runtime and state-machine defects require an executed
assertion, not compilation alone.

For embedded HAL changes, prefer a host-side mock, register abstraction, or
pure helper that observes the repaired behavior. Cross-compiling an example is
useful regression evidence but is not a behavioral target test unless the
reported defect is itself a compilation or API failure. Do not claim physical
peripheral behavior from a compile-only signal.

The prepared image contains artifacts compiled from the base source. Because
the executor applies gold.patch later, both test scripts must invoke the
relevant Cargo build or test command so changed source is recompiled
incrementally. Never rely only on a binary already present in the prepared
image.

regression.sh should run a narrow, meaningful related unit test, example
compile, or protocol behavior that is expected to pass on both base and gold.
It cannot duplicate the target stimulus or merely print tool versions.

## Result Matrix and Resources

Use the local executor with a case-owned prepared image. It supplies four
fresh containers with host networking, 8 CPUs, 64 GiB memory, and
/workspace/embassy as the workdir.

The required outcomes are:

| Stage | Required outcome |
|---|---|
| base_test | intended target failure |
| base_regression | pass |
| gold_test | pass |
| gold_regression | pass |

Apply the status definitions and acceptance rules from
case-validation-contract.md directly; do not redefine or weaken them.
