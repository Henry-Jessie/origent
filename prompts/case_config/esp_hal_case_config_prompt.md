# esp-rs/esp-hal Case-Configuration Addendum

This addendum supplements prompts/case_config/common_case_config_prompt.md.
The validation contract in
skills/repo-template/references/case-validation-contract.md
remains authoritative for ownership, script rules, result fields, status
definitions, and acceptance.

## Repository Profile

Use the existing profile explicitly:

~~~text
profile: rustup-multitarget
repository image: hwe-esp-hal-rustup-multitarget:v2
workdir: /workspace/esp-hal
template: harness.repos.rust.esp_hal:template
~~~

The candidate set spans January 2022 through May 2026, 420 selected rows, and
404 unique base commits. The history has three repository-layout epochs but one
durable environment:

- early 2022 has a root workspace, esp-hal-common, and per-chip HAL crates;
- mid-2022 through early 2024 commonly has no root Cargo.toml, while the
  per-chip crates and esp-hal-common remain;
- from February 2024 onward the unified esp-hal crate, root xtask workspace,
  and package-level/excluded manifests are used.

No selected commit requires a submodule. One historical feature-branch base is
reachable through a retained carrier ref already fetched into the repository
image.

The profile contains:

~~~text
Rust/Cargo 1.88.0
nightly-2024-06-12
ESP Xtensa toolchain 1.88.0.0 as +esp
legacy ESP Xtensa toolchain 1.67.0.0 as +esp-legacy
riscv32imc-unknown-none-elf
riscv32imac-unknown-none-elf
riscv32imafc-unknown-none-elf
GNU RISC-V GCC/binutils
Clang/LLVM 14
~~~

The normal ESP environment is sourced automatically in fresh containers.
Source /opt/esp/export-esp-legacy.sh explicitly before using cargo +esp-legacy.
The profile exposes its toolchain selectors only under the `HWE_ESP_HAL_*`
namespace, so they do not collide with configuration keys consumed by
`esp-config`.

Every Cargo command in `prepare_script`, `test.sh`, and `regression.sh` must run
through `cargo-resume`, for example `cargo-resume cargo +1.88.0 check ...`.
The helper repeats only commands terminated with exit code 143, keeps the same
Cargo cache and target directory, stops after 12 attempts, and returns every
other exit code unchanged. Do not add another retry loop or invoke bare Cargo.

## Commit-Specific Preparation

The case-owned prepare_script runs after checkout and must contain every
commit-specific action. Start with the required shebang and strict shell mode.
Do not apply the gold patch or change commits.

Use explicit toolchains and manifests. A useful stable baseline is:

~~~bash
rustup override set 1.88.0
cargo-resume cargo +1.88.0 metadata --manifest-path <manifest> \
  --format-version 1 --no-deps
~~~

For RISC-V firmware compilation, always select exactly one chip feature and an
appropriate target. Typical patterns are:

~~~bash
cargo-resume cargo +1.88.0 check --manifest-path esp-hal/Cargo.toml \
  --lib --no-default-features --features esp32c3,unstable \
  --target riscv32imc-unknown-none-elf

cargo-resume cargo +1.88.0 check --manifest-path esp-alloc/Cargo.toml \
  --no-default-features --features esp32c3,<case-feature> \
  --target riscv32imc-unknown-none-elf
~~~

For historical Xtensa code, use cargo +esp-legacy only when evidence shows the
1.67 compiler is needed. For unified/newer Xtensa code, use cargo +esp. Source
the matching export file so the linker is on PATH. Xtensa targets do not ship a
precompiled `core`; use the profile's verified Rust source with Cargo
`-Z build-std=core` or `-Z build-std=core,alloc`, for example:

~~~bash
source /opt/esp/export-esp.sh
cargo-resume cargo +esp check --manifest-path esp-hal/Cargo.toml \
  --lib --no-default-features --features esp32s3,unstable \
  --target xtensa-esp32s3-none-elf -Z build-std=core
~~~

Older code that requires the 1.67 compiler uses `esp-legacy`, while newer
unified code uses `esp`. A missing precompiled Xtensa `core` is handled with
`-Z build-std=core`.

Do not assume root-workspace commands work. Many packages are deliberately
excluded from the root workspace, and the root manifest is absent in the
mid-history epoch. Prefer --manifest-path. If an old standalone package is
incorrectly captured by an enclosing workspace, a test may temporarily move
the root manifest and restore it with a trap; do not leave the repository
layout altered by preparation.

The earliest manifests reference historical jessebraham PAC Git branches that
are no longer publicly fetchable. First look for a focused host-side or
isolated proc-macro route that does not resolve those unrelated dependencies.
If the target behavior genuinely requires an unavailable dependency, report
the evidence under the contract status definitions; an authentication-shaped
Git failure for a deleted public dependency is not the intended base failure.

## Focused Verification Routes

Prefer software-observable routes that do not require a board:

- esp-hal-procmacros: run focused host unit tests, or generate a temporary
  consumer crate and compile macro expansion. For ELF-processing behavior,
  create the ELF/input inside the test and check compiler or generated-program
  output.
- esp-metadata and clock/config generation: run the generator or focused host
  tests and parse its generated output. Do not inspect source text as the
  result signal.
- esp-config: host tests commonly need --features build.
- esp-bootloader-esp-idf: host-side parsing and fixture-driven tests can be
  useful when all required fixtures are present in the supplied patch.
- public type or trait behavior: create a temporary consumer crate inside
  test.sh and compile or run it against the checked-out path dependency.
- driver changes without a host model: a focused RISC-V compile can be a
  supporting check, but it is not by itself a runtime behavioral assertion.
  Use it as the target signal only when the repaired behavior is specifically
  an API, trait, or compile-time contract.

Useful regression routes include the nearest existing host unit-test module or
a chip-specific cargo check for the same crate with a related feature set.
Examples observed to work in the profile include:

~~~bash
cargo-resume cargo +1.88.0 test --manifest-path esp-hal-procmacros/Cargo.toml --lib
cargo-resume cargo +1.88.0 test --manifest-path esp-hal-procmacros/Cargo.toml \
  --features has-lp-core --lib
cargo-resume cargo +1.88.0 check --manifest-path esp-hal/Cargo.toml \
  --lib --no-default-features --features esp32c3,unstable \
  --target riscv32imc-unknown-none-elf
~~~

Some library manifests set test = false, and cargo test with a filter succeeds
even when it runs zero tests. Require a real compile/run assertion and inspect
the dynamic command output; do not accept a zero-test success as the target or
regression signal.

## Script and Patch Traps

test.sh and regression.sh must each create all temporary crates, ELF files,
fixtures, linker scripts, and configuration under a fresh temporary directory,
and remove them with a trap. Use path dependencies back to
/workspace/esp-hal. Keep their bytes identical across base and gold stages.

Compilation failures count as the intended base failure only when the exact
target API, trait, macro diagnostic, or generated-behavior signature is
observed. Dependency resolution failures, missing chip features, wrong targets,
and linker/toolchain errors are error.

The normalized candidate patch can occasionally mention a binary fixture
without carrying applicable binary content. The local executor owns patch
application. If the supplied gold patch cannot apply, do not synthesize or
fetch a replacement and do not fetch the PR head; classify the case using the
contract's task-quality status.

HIL tests under hil-test and many examples require probe-rs plus physical ESP
hardware. Do not claim they ran in local Docker. A boardless compile may be a
regression check, but choose a host-side behavioral route for test.sh when one
exists.

## Required Validation

Use the same self-contained test.sh and regression.sh in the four required
fresh-container stages:

~~~text
base_test        -> intended target failure
base_regression  -> pass
gold_test        -> pass
gold_regression  -> pass
~~~

Render a case-owned prepared image using the complete case-owned
prepare_script. Run only through the supplied local executor with host
networking, /workspace/esp-hal, 8 CPUs, and 64 GiB. Generation alone is not
acceptance: result.json must satisfy the contract and later pass independent
local-Docker reverify.
