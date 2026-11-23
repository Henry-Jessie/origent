# Veryl Case-Configuration Addendum

This addendum is repository-specific guidance for `veryl-lang/veryl`. The
authoritative artifact ownership, script rules, result schema, status meanings,
and acceptance policy are in
`skills/repo-template/references/case-validation-contract.md`.
Do not weaken or duplicate that contract here.

## Profiles and workdir

The template import is `harness.repos.rust.veryl:template`. Both profiles use
`/workspace/veryl` and contain a full repository clone, Rust/Cargo, common native
build tools, Python 3 with venv support, Icarus Verilog 11, and Verilator 5.006.

- `rust179-cargo3` uses repository image
  `hwe-veryl-rust179-cargo3:v1`. Select it only when the checked-out
  `Cargo.lock` header says `version = 3`.
- `rust191-cargo4` uses repository image
  `hwe-veryl-rust191-cargo4:v1`. Select it when the checked-out `Cargo.lock`
  header says `version = 4` and the locked Cranelift/Wasmtime epoch remains below
  Cranelift 0.131 / Wasmtime 44.
- `rust192-cargo4` uses repository image
  `hwe-veryl-rust192-cargo4:v1`. Select it for lockfile-v4 bases that lock
  Cranelift 0.131 or Wasmtime 44, whose crates declare Rust 1.92 as their MSRV.

This boundary comes from the selected history: 98 candidate bases use lockfile
v3, and 301 use lockfile v4. Lockfile v4 entered the history on 2024-12-16;
Rust 2024 entered on 2025-02-25 and is covered by `rust191-cargo4`. Do not select
a profile from PR date alone. Verify the lock header and, for v4, the locked
`cranelift-codegen` or `wasmtime-internal-core` version at `base_sha`.

## Build and verification routes

Veryl is a Cargo workspace whose usual repository regression is
`cargo test --locked`. Prefer the smallest crate that contains the affected
behavior:

- parser/analyzer behavior: `veryl-parser`, `veryl-analyzer`, or the `veryl`
  CLI with `veryl check`;
- formatting or emitted SystemVerilog: `veryl-formatter`, `veryl-emitter`, or
  the `veryl` CLI with `veryl build`, followed by a dynamic HDL compile when
  useful;
- native testbench/simulator behavior: `veryl-simulator` or a temporary Veryl
  project containing a `#[test(...)]` module, executed by `veryl test`;
- external simulation: `veryl test --sim verilator` when the target actually
  depends on Verilator; Icarus may be used directly for compatible generated
  Verilog/SystemVerilog.

Use `cargo-resume build --locked --jobs 2 -p veryl` when a CLI binary is needed, then
invoke `/workspace/veryl/target/debug/veryl`. The lower job count is deliberate:
the workspace contains expensive generated parser and simulator crates. One
test execution may use up to the contract's 1,200 seconds.

A CLI built by `prepare_script` is only a warmed base-state cache. Every
`test.sh` and `regression.sh` that invokes a binary under
`/workspace/veryl/target/` must rebuild the corresponding package in that same
script before invoking the binary. For the Veryl CLI route, run:

```bash
cargo-resume build --locked --jobs 2 -p veryl
test -x /workspace/veryl/target/debug/veryl
```

Run this in both target and regression scripts. Base stages normally reuse the
prepared incremental cache, while gold stages must recompile source files
changed by `gold.patch`. Do not rely only on an executable created during
preparation, run `cargo clean`, remove `target/`, or change `CARGO_TARGET_DIR`.
For a focused Cargo-test route, invoke the selected test through
`cargo-resume test ...` inside each validation script so Cargo performs the same
patch-aware rebuild.

For a self-contained CLI test, create an isolated directory with `mktemp -d`,
write its `Veryl.toml` and source files inside that directory, and run the built
CLI there or pass the temporary source path to `veryl check`. Historical bases
use both `.vl` and `.veryl`; inspect the checked-out tree and use the extension
understood by that base. The script must remove or leave all such files under
the temporary directory, not the repository.

Useful observable signals include:

- analyzer exit status and emitted diagnostics from a temporary Veryl source;
- emitted HDL compiled or simulated by Icarus/Verilator;
- native Veryl testbench assertions and process exit status;
- focused Cargo unit tests that execute parser/analyzer/emitter/simulator code.

Do not use source-text inspection, snapshot-file comparison without executing
the tool, or `git diff` as the behavioral oracle.

## Preparation and historical traps

The case-owned `prepare_script` must be complete for its selected base. At a
minimum, confirm the chosen lock epoch, run locked Cargo metadata, and fetch the
locked dependencies. A suitable core is:

```bash
lock_version="$(awk '/^version = [0-9]+$/ {print $3; exit}' Cargo.lock)"
test "$lock_version" = "<3-or-4>"
cargo metadata --locked --format-version 1 --no-deps >/tmp/veryl-metadata.json
cargo-resume fetch --locked
```

All repository images provide `cargo-resume`, which invokes Cargo again only
when Cargo exits with 143 and keeps the same container and `target/` directory
for incremental continuation. The helper makes at most 12 attempts and returns
every other Cargo exit code unchanged. Use it for locked fetch, build, and test
commands instead of embedding retry loops in case scripts. Do not remove
`target/` or change the target directory. If `cargo-resume` exhausts its bounded
attempts, classify the external termination as `error`, not as the intended
fail-to-pass signal.

The Rust 1.92 image warms the first Cranelift 0.131 / Wasmtime 44 dependency
epoch during its base build. A single later cold-build timeout may still be
reported as infrastructure evidence; do not change the shared profile unless
the bounded helper repeatedly exhausts on the same dependency epoch.

The repository accumulated several submodules over time (`doc`, historical
standard-library paths, syntax highlighters, discovery, and support tools).
They are intentionally not initialized by the profiles because the core Cargo
CLI/analyzer/emitter/simulator paths do not need them. Initialize only the exact
submodule path required by the selected case in `prepare_script`; do not run a
blanket recursive initialization.

Other traps:

- respect `Cargo.lock` and use `--locked`; do not regenerate it to make a base
  compile;
- do not install a different Rust toolchain inside a case instead of selecting
  the correct profile;
- do not assume all historical bases have the native simulator, cocotb support,
  the same workspace members, or the same test-case directory spelling;
- Verilator 5.006 is available, but a case needing a newer, repository-wide
  simulator capability is a template issue rather than permission to download
  an arbitrary simulator in `test.sh`;
- install case-specific Python packages in a venv from `prepare_script`, never
  into the system Python environment.

## Required scripts and outcomes

Persist one complete `prepare_script` in `result.json` and exactly two scripts,
`test.sh` and `regression.sh`. Both test scripts must start with the required
strict Bash header, create all stimuli internally, run real compilation or
execution, and use exit status as the primary signal. `regression.sh` should
exercise meaningful nearby behavior through the same crate or CLI route but
must not duplicate `test.sh`.

The local executor owns checkout, patch application, baseline restoration, and
fresh containers. Use a case-owned prepared image. Every validation stage must
run with local Docker, host networking, `/workspace/veryl`, 8 CPUs, and 64 GiB:

| Stage | Required outcome |
|---|---|
| `base_test` | intended target failure |
| `base_regression` | pass |
| `gold_test` | pass |
| `gold_regression` | pass |

Use the exact status definitions and failure stages from the case-validation
contract. A compilation error, missing dependency, external termination, or
malformed temporary project is `error`, not an intended `fail`.
