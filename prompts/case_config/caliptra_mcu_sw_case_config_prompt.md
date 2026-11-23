# Caliptra MCU SW Case-Configuration Addendum

This addendum applies only to `chipsalliance/caliptra-mcu-sw`. The common Case
prompt and `case-validation-contract.md` remain authoritative for ownership,
scripts, result fields, status meanings, the four-stage matrix, and acceptance.

## Repository Profiles

Use template `harness.repos.rust.caliptra_mcu_sw:template`. Every profile uses
workdir `/workspace/caliptra-mcu-sw` and the following repository-level image:

| `rust-toolchain.toml` channel | Profile | Repository image |
| --- | --- | --- |
| `nightly-2024-10-01` | `nightly_2024_10` | `hwe-caliptra-mcu-sw-nightly-2024-10:v2` |
| `nightly-2025-02-15` | `nightly_2025_02` | `hwe-caliptra-mcu-sw-nightly-2025-02:v2` |
| `1.85` | `stable_1_85` | `hwe-caliptra-mcu-sw-stable-1-85:v2` |

Select by reading the supplied base commit's root `rust-toolchain.toml`, not by
PR date or branch name. Candidate history contains parallel branches: the 361
selected rows comprise 58 `nightly-2024-10-01`, 74 `nightly-2025-02-15`, and
229 `1.85` bases, and their date ranges overlap. The template carries full Git
history and explicitly retains PR 51 ancestry so its otherwise unreachable base
commit is available.

## Build and Verification Layout

This is a Rust workspace with `cargo xtask` as the project-wide entry point.
Historical candidates use normal `cargo test`; recent `cargo xtask test` uses
Cargo Nextest. Prefer the narrowest direct Cargo package, manifest, target, and
exact test filter that exercises the repaired behavior. Useful forms include:

```bash
cargo test --locked -p <root-workspace-package> <module::test> -- --exact --nocapture
cargo test --locked --manifest-path <member>/Cargo.toml <test-filter> -- --nocapture
cargo test --manifest-path ocp-eat-verifier/Cargo.toml -p ocptoken \
  --test <integration-test> <filter> -- --exact --nocapture
cargo xtask registers-autogen --check
```

Package and directory names changed substantially across history; inspect the
selected base's root workspace members and the affected crate manifest before
choosing a command. Host-side unit tests in emulator, protocol, register, image,
and verifier crates are normally the fastest credible route. Firmware and ROM
tests may require the pinned `riscv32imc-unknown-none-elf` target, `rust-src`,
LLVM tools, and RISC-V GNU binutils already present in the selected profile.
Each Profile fixes `RUSTUP_TOOLCHAIN` to its installed channel so a host-only
test does not ask rustup to synchronize or download unrelated targets from the
checked-out `rust-toolchain.toml`.

The root lockfile contains Git dependencies whose repositories contain deep
submodule graphs. A root-workspace Cargo command can fetch Caliptra RTL, DPE,
I3C, Adams Bridge, Tock, and related repositories even for a focused package.
Keep Cargo at the Profile default of one build job; the container CPU ceiling
does not reduce the host CPU count visible to Cargo, and unconstrained Rust
compilation can create hundreds of processes on this host. All three images
also provide `/usr/local/bin/cargo-resume`, which repeats the same Cargo command
only after exit 143 and preserves the Cargo home and target directory. Use that
helper for dependency fetches and compile/test commands in `prepare_script`;
do not add a second retry loop.
The complete case-owned `prepare_script` should run the exact intended Cargo
build with `--no-run` (or the exact required `xtask` build) so dependencies and
compiled artifacts are baked into the prepared image. Do not put dependency
fetching, tool installation, or generated-code preparation in `test.sh` or
`regression.sh`, and do not add retry loops.

Keep `CARGO_TARGET_DIR` at `/workspace/caliptra-mcu-sw/target` while compiling
the exact probes in `prepare_script`. Do not compile in a mounted cache path and
then copy or move the target directory: Cargo and build-script metadata retain
absolute paths, causing every fresh validation container to rebuild the full
dependency graph. The Profile's BuildKit cache is limited to Cargo registry and
Git downloads; the final target directory is stored directly in the prepared
image.

The nested `ocp-eat-verifier` workspace historically has no committed lockfile;
dependency resolution can drift. Resolve and compile it once in
`prepare_script`, then use the resulting prepared image for all four stages.
If a recent `cargo xtask test` route truly requires Nextest, install a version
compatible with Rust 1.85 during `prepare_script`; direct `cargo test` is
preferred when it exercises the same behavior.

## Submodules and Hardware Boundaries

Top-level Git submodules changed from `hw/i3c-core` plus `hw/caliptra-ss` to only
`hw/caliptra-ss`. Most focused host tests do not require either. Initialize only
the exact submodule paths needed by the chosen dynamic flow in
`prepare_script`, while the template still owns checkout of `base_sha`.

FPGA, HIL, realtime UIO, network-device, and physical I3C flows are not suitable
for a local-Docker Case unless the same behavior has a software emulator route.
The profile intentionally does not contain an AArch64 GNU linker because it
conflicts with the historical multilib toolchain and is only used by FPGA/HIL
workflows. Do not classify a physical-hardware-only candidate as a template
failure.

## Test-Script Guidance

`test.sh` and `regression.sh` must each create temporary test sources or stimuli
internally and remove them with a trap. A temporary Rust integration test may be
placed in the affected crate's `tests/` directory when it observes public
behavior; a crate-local temporary unit module is appropriate only when the
behavior is otherwise inaccessible. Never decide results by reading source,
diffs, or `gold.patch`.

Use exact test filters and emit an unambiguous behavioral marker. The target
script must fail on the base because its dynamic assertion observes the broken
behavior, then pass on gold. The regression script should exercise a nearby
invariant or an existing exact test and must pass on both states. Avoid broad
`cargo xtask precheckin`, whole-workspace suites, or thousands of unrelated CPU
instruction tests once a focused command proves the matrix.

The local executor must create a case-owned prepared image and run these stages
in four fresh local containers at 8 CPU and 64 GiB:

| Stage | State | Script | Required result |
| --- | --- | --- | --- |
| `base_test` | base | `test.sh` | intended behavioral `fail` |
| `base_regression` | base | `regression.sh` | `pass` |
| `gold_test` | base plus gold patch | `test.sh` | `pass` |
| `gold_regression` | base plus gold patch | `regression.sh` | `pass` |

Use the exact status definitions and failure stages in
`case-validation-contract.md`. A missing dependency or unrelated Cargo failure
is `error`, not the intended base `fail`; an unusable physical-only task or a
historically drifting task may be a task-quality issue, while only a durable
repository-level missing capability is `repo_template_needs_update`.
