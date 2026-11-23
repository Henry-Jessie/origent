# probe-rs Case Configuration Guidance

Use `harness.repos.rust.probe_rs:template` with the explicit `rustup-history`
profile.

## Repository and Profile

- Repository: `probe-rs/probe-rs`
- Workdir: `/workspace/probe-rs`
- Base image: `hwe-probe-rs-rustup-history:v5`
- Profile: `rustup-history`
- Runtime: fresh local Docker containers with host networking, 8 CPUs and 64 GiB

Invoke the supplied local executor with `--stage-timeout 2400`. A focused Cargo
test can still spend more than 1,200 seconds rebuilding patched downstream crates
from the warmed target tree under concurrent storage load.

The selected history spans the early `ocd` workspace, later `probe-rs` workspaces,
Cargo lockfile transitions, and committed Rust toolchain pins. A selected baseline
with `rust-toolchain.toml` or `rust-toolchain` controls its own toolchain; an unpinned
baseline uses the profile's verified stable toolchain and regenerated lockfile.

## Complete Preparation

The case-owned `prepare_script` must be complete. The standard preparation is:

```bash
/usr/local/bin/hwe-probe-rs-prepare
```

It selects the historical toolchain, normalizes yanked historical `cargo_toml`
constraints and obsolete moving-git `jaylink` declarations when an unpinned
workspace needs a new lockfile by pinning the last compatible pre-base Git
revision. It
likewise preserves historical `cmsis-pack`
version constraints on crates.io instead of resolving a moving Git branch, then
resolves Cargo
metadata, and compiles the main library tests without running them. The prepared
image retains its Cargo registry, git sources, and `target/` products so fresh
validation containers start from the same warmed dependency state. Add
case-specific feature flags or generated fixtures only
when the selected behavior requires them. Do not apply the gold patch during
preparation.

Gold-stage containers apply the patch after the prepared image was built. Every
`test.sh` and `regression.sh` must run the focused Cargo command needed to rebuild
the affected crate before evaluating the result. Invoke it through the image helper,
for example `cargo-resume cargo test ...`, `cargo-resume cargo test --no-run ...`, or
`cargo-resume cargo run ...`; do not invoke bare `cargo`. The helper only resumes a
command terminated with exit code 143 inside the same fresh container, preserving
completed compilation units. Do not rely on a base-state binary under `target/`.

## Hardware-Independent Verification

Prefer behavior that can be exercised without a physical debug probe or target:

- flash layout, range, erase, fill and progress algorithms;
- target YAML parsing and registry logic;
- debug information, source location, stack, breakpoint and variable algorithms
  using case-owned fixtures or repository test fixtures;
- semihosting request parsing and host-side responses;
- fake-probe, dry-run or mock-memory paths already provided by probe-rs;
- protocol framing and RPC/DAP request handling through focused unit tests.

Run one relevant library test or a small directly targeted filter. Avoid an entire
workspace test suite when a package and test-name filter establishes the required
matrix. Actual USB probes, attached MCUs, flashing hardware and vendor servers are
outside this Profile.

The target and regression scripts may inspect stdout, errors, snapshots, generated
reports and exit status from the dynamic Cargo command. They must not inspect source
text, `git diff`, static patch contents or task metadata as a pass/fail substitute.

## Script Rules

All three scripts begin with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

Create temporary fixtures under `mktemp -d` and clean them with a trap. Keep the
target focused on one repaired behavior. The regression covers one or a few directly
related invariants that already work on the base commit. Do not use unrelated broad
suites, duplicate builds, or evidence-free retry chains.

Cargo may need the git index protocol on old toolchains and the sparse protocol on
new ones. Preserve the profile's selected toolchain and registry settings. Use
`cargo-resume` for each Cargo command; do not implement another retry loop. A missing
physical probe or an unavailable proprietary service is not an intended target
failure.

## Required Matrix and Statuses

| Stage | Expected result |
|---|---|
| `base_test` | fail with the intended target signature |
| `base_regression` | pass |
| `gold_test` | pass with the intended target signature |
| `gold_regression` | pass |

Follow `skills/repo-template/references/case-validation-contract.md`
for ownership, forbidden operations, result fields, status meanings, mechanical
acceptance and independent reverify. Persist complete `prepare_script`, `test.sh`,
`regression.sh`, and `result.json` artifacts.
