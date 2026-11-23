# `VHDL-LS/rust_hdl` repository addendum

Select a repository profile from the base commit's source epoch:

- `stable` (`hwe-rust-hdl-stable:v1`, Rust 1.98.x): the four lockless 2018
  `vhdl_parser` candidates and the 2026 `vhdl_syntax` candidates.
- `legacy` (`hwe-rust-hdl-legacy:v1`, Rust 1.87.x): candidates from the 2020
  `vhdl_lang` rename through the 2025 candidates.
- template import: `harness.repos.rust.rust_hdl:template`
- template workdir: `/workspace/rust_hdl`
- language: Rust/Cargo workspace

## Profile and history evidence

The candidate set spans 2018-11 through 2026-05 (66 rows, 61 unique base
commits). CI uses the Rust stable channel throughout. The workspace begins as a
lockless Rust-2015 `vhdl_parser`/`vhdl_ls` workspace, gains `Cargo.lock` and
Rust-2021/workspace-resolver-2 in 2023, and reaches the current
Rust-2021/edition-2024 mixed workspace with an MSRV of 1.87. Rust 1.98 compiles
the 2018 and 2026 endpoints, but rejects macro syntax present in the intervening
history; that observed incompatibility defines the `legacy` split.

Both prepared images use Debian Bookworm build tools, full Git history,
`GIT_LFS_SKIP_SMUDGE=1`, Cargo sparse-index networking, and a bounded
`cargo-resume` helper that retries commands terminated with status 143. Rust
1.98 hard-errors the legacy trailing-semicolon macro syntax present in parts of
the 2020-2025 history; classify a worker that selects `stable` for that epoch
as a profile-selection error and rerun it with `legacy`. The `legacy` image
sets `RUSTFLAGS=-Ainvalid_reference_casting` because Rust 1.87 otherwise denies
two historical unsafe-reference compatibility sites in 2023 sources before a
case test can run; do not override this repository compatibility flag in a case
script. The repository's example VHDL corpora are not required submodules for the Rust unit
and integration tests; do not initialize `.gitmodules` entries unless a case's
own dynamic test explicitly needs one.

## Exploration and preparation guidance

Inspect `case.json`, `gold.patch`, and the selected base commit using Git. The
gold patch is available only to the local executor; never read it from a test
script. Select the narrowest affected crate and test module. Useful commands,
run only inside the prepared Docker image, include:

```bash
cargo metadata --format-version 1 --no-deps
cargo test -p vhdl_lang <focused-filter> -- --exact
cargo test -p vhdl_ls <focused-filter> -- --exact
cargo test -p vhdl_syntax <focused-filter> -- --exact
cargo test --workspace -- --list
cargo run -p vhdl_ls -- --help
```

Older bases may have only `vhdl_parser` instead of `vhdl_lang`, may lack a lock
file, and may use Rust-2015 syntax. Use the manifest/package names present at
the supplied `base_sha`; do not assume the current crate layout. The lockless
2018 candidates that use TOML declare `toml = "^0"`; current resolution selects TOML 0.9 and
makes the legacy `config_from_str` test fail. Lockless 2020–2021 workspaces
also resolve `url` 2.5.x and ICU 2.3 transitive dependencies, which require
rustc 1.88 and therefore cannot build on the evidence-based legacy Rust 1.87
profile. For a lockless base whose manifests declare TOML, pin it in the
case-owned `prepare_script` before compiling:

```bash
cargo-resume cargo update -p toml --precise 0.4.10
```

After that command creates `Cargo.lock`, inspect the resolved `url` entries. If
URL 2.x is present (the 2020–2021 epoch), also run
`cargo-resume cargo update -p url --precise 2.4.1`. Do not apply that URL pin
to a 2018 lockfile containing only URL 1.x.

Do not treat these dependency-drift failures as a target signal.
Avoid broad workspace tests when a focused unit or integration test can observe
the changed behavior. If generated code or snapshots are needed, create them
in `prepare_script` after checkout and before the baseline snapshot. The
prepare script must not inspect or apply `gold.patch`, change commits, or decide
test outcomes.

Cargo compilation on the shared host can occasionally receive SIGTERM (exit
143). The image provides `/usr/local/bin/cargo-resume`; wrap every Cargo command
in `prepare_script`, `test.sh`, and `regression.sh` as `cargo-resume cargo ...`
so an interrupted compile resumes rather than being misclassified as a target
failure.

The prepared-image Dockerfile mounts the Cargo target directory as a BuildKit
cache, so binaries produced only during `prepare_script` are not persisted in
the prepared image. Every fresh-container script must invoke its own focused
`cargo-resume cargo build`, `cargo-resume cargo test`, or `cargo-resume cargo
run` before using an executable; never assume `target/debug/vhdl_ls` exists.
Keep `CARGO_TARGET_DIR` inside `/workspace/rust_hdl` because the language server
locates bundled `vhdl_libraries` relative to its executable path.
When creating temporary Rust integration tests, create the selected crate's
`tests/` directory first (`mkdir -p <crate>/tests`); older bases may not contain
it yet.

Analysis and language-server tests must load the repository's bundled standard
VHDL library. Prefer an existing repository test helper that initializes the
standard library. A bare `Project` fixture can panic on a missing
`std.standard`; CLI/server epochs that expose the option should receive
`--libraries /workspace/rust_hdl/vhdl_libraries/vhdl_ls.toml`. Confirm the
option and path at the selected base instead of assuming one API across epochs.

## Test and regression scripts

`test.sh` must dynamically exercise the behavior repaired by the supplied patch,
with a focused Cargo test, a temporary Rust/VHDL fixture, or an executable
driven through Cargo. It must fail on the base state for the intended reason and
pass after the patch. Emit a stable, concise target-failure marker and a
target-pass marker in output; pass those exact non-empty markers to the local
executor.

`regression.sh` must be a distinct, meaningful related check that passes on both
base and gold states (for example, an adjacent parser/completion/API invariant).
Both scripts must be self-contained, use the required bash strict-mode header,
create temporary inputs internally, and avoid source-text or diff inspection,
patch/reset operations, persisted helper files, and gold-specific
implementation details.

## Validation contract

The local executor builds a case-owned prepared image from the selected profile
and runs each stage in a fresh host-networked Docker container with the template
workdir, 8 CPUs, 64 GiB memory, and a 2,048-PID limit. The required matrix is:

| stage | state | script | expected |
| --- | --- | --- | --- |
| `base_test` | base only | `test.sh` | intended failure (`fail`) |
| `base_regression` | base only | `regression.sh` | pass |
| `gold_test` | base + gold patch | `test.sh` | pass |
| `gold_regression` | base + gold patch | `regression.sh` | pass |

Write all required fields and statuses exactly as defined in
`references/case-validation-contract.md`. Only a complete four-stage matrix
with `status: success` is accepted; use `task_quality_issue`, `uncreatable`, or
`repo_template_needs_update` only with evidence-backed failures and preserve
the required result fields.
