# pulp-platform/ara Case-Configuration Addendum

Apply this addendum only to `pulp-platform/ara`. The common Case prompt and the
Skill's `case-validation-contract.md` remain authoritative for artifact ownership,
the four-stage matrix, result fields, status meanings, and acceptance.

## Profiles and boundary

The repository workdir is `/workspace/ara`. Select exactly one existing profile:

- `legacy-submodules-vlt4` / `hwe-ara-legacy-submodules-vlt4214:v1`: use when
  `base_sha` predates commit `6cb2c88915c5c8f988b896cc1f4eae4202318863`.
  These trees keep RTL dependencies as gitlinks under `hardware/deps` and use the
  Verilator 4 generation. All supplied candidates through PR 226 are in this
  epoch.
- `modern-bender-vlt5` / `hwe-ara-modern-bender-vlt5012:v1`: use when commit
  `6cb2c88915c5c8f988b896cc1f4eae4202318863` is an ancestor of `base_sha`.
  These trees use Bender checkout for RTL dependencies and Verilator 5.012. All
  supplied candidates from PR 267 onward are in this epoch.

If chronology is unclear, check ancestry against the normalized clone with
`git merge-base --is-ancestor`; do not guess from a source-file date.

Both profiles contain Bender 0.27.3, a RISC-V bare-metal GCC toolchain, Icarus
Verilog, and the epoch-specific Verilator under `/opt`. `PATH` and
`VERILATOR_ROOT` are already set. Ara-compatible convenience links are present at
`install/riscv-gcc` and `install/verilator`. The profiles also expose
`VERILATOR_TEST_FLAGS=-Wno-fatal` for case-owned Verilator commands. Ara Makefiles
before December 2022 do not consume that variable, so a focused direct invocation
must pass `-Wno-fatal` explicitly when unrelated historical warnings would
otherwise abort elaboration; keep explicit `-Werror-*` checks effective.
The source-built Verilator layout is normalized for both Ara's historical
`install/verilator/include` expectation and standalone `verilator --build` flows;
`/opt/verilator/bin/verilator_includer` is therefore available in addition to the
upstream data-directory copy.
The image also provides LLVM's `llvm-objdump` and the historical
`install/riscv-llvm/bin/llvm-objdump` path used by older application Makefiles.

## Complete case-owned preparation

The repository base image supplies durable tools. The prepared-image renderer
checks out the selected commit before the case-owned `prepare_script` and, for the
legacy profile only, pre-materializes `hardware/deps` as plain files while the
original full-history Git metadata is still available. The case-owned
`prepare_script` must perform all remaining commit-specific preparation.

For `legacy-submodules-vlt4`, `hardware/deps` is already populated when the
case-owned script starts. Do not run `git submodule update`, attempt to reinitialize
those dependencies, or depend on their removed nested `.git` metadata. Normally
only restore Ara's Bender convenience link:

```bash
ln -sfn /opt/bender/bender hardware/bender
if [[ -f hardware/patches/0001-tech-cells-generic-sram.patch ]]; then
  patch --directory=hardware/deps/tech_cells_generic \
    --strip=1 --forward --batch \
    < hardware/patches/0001-tech-cells-generic-sram.patch
fi
if [[ -f hardware/patches/0002-cva6-cache-size.patch ]]; then
  patch --directory=hardware/deps/cva6 \
    --strip=1 --forward --batch \
    < hardware/patches/0002-cva6-cache-size.patch
fi
```

These are the plain-tree equivalent of the historical `apply-patches` target,
which expects dependency-local Git metadata that the renderer intentionally
removes. Apply each patch present at the selected commit once; omitting the SRAM
patch can make otherwise valid Verilator-4 trees fail during elaboration.

Do not initialize the enormous compiler, LLVM, or Spike submodules unless the
chosen dynamic route actually needs them. Prefer the installed cross compiler for
focused software builds.

For `modern-bender-vlt5`, normally include the equivalent of:

```bash
ln -sfn /opt/bender/bender hardware/bender
make -C hardware checkout
```

Run that checkout once in `prepare_script`; do not repeat it in `test.sh` or
`regression.sh` when the prepared dependency tree already matches `Bender.lock`.
If a gold patch changes the lockfile, a self-contained validation script may refresh
only the affected dependency after first comparing its checked-out revision with
the current lockfile. Avoid deleting an already-correct dependency in base-state
stages (Bender's local hardlink cache can otherwise become invalid on overlay
filesystems).

Use the checked-in `Bender.lock`; do not run `bender update`. Install Python
requirements selectively when a case needs them. Historical
`python-requirements.txt` files include obsolete or renamed packages, so an
unqualified full-file install is often unnecessary and brittle.

## Verification routes

Ara is SystemVerilog RTL with C/C++ Verilator testbench code and bare-metal RISC-V
programs. Useful repository entry points include:

- `make -C hardware verilate config=2_lanes` for the smallest full Ara model;
- `make -C hardware app=<name> simv config=2_lanes` after the matching program and
  model exist;
- `make -C apps riscv_tests config=2_lanes` and focused targets under
  `apps/riscv-tests/isa/rv64uv` for instruction behavior;
- Bender-generated Verilator file lists for focused elaboration or simulation;
- a self-contained temporary SystemVerilog testbench around an affected leaf
  module when compiling the full SoC would be disproportionate.

The legacy Bender target set generally uses `rtl`, `ara_test`, `cva6_test`, and
`verilator` with `RVV_ARIANE=1`. Modern trees additionally use
`cv64a6_imafdcv_sv39`, the `tech_cells_generic` SRAM/clock targets,
`ARIANE_ACCELERATOR_PORT=1`, and in recent trees `COMMON_CELLS_ASSERTS_OFF`.
Read the selected commit's `hardware/Makefile` before constructing a file list;
target names and defines are not uniform over the history.

Full Ara model compilation is resource intensive. The upstream CI serializes its
configuration matrix from the modern epoch onward. Keep a case focused, use
`config=2_lanes`, and avoid concurrent nested builds. Every local-executor stage
still runs in its required fresh container with 8 CPUs and 64 GiB.

## Test construction guidance

Most selected changes affect lane control, mask, floating-point, slide, reduction,
or load/store RTL. A strong `test.sh` drives the repaired transaction or
instruction through compiled RTL and checks an observable output, handshake,
result, or assertion. A strong `regression.sh` drives a nearby unaffected operation
through the same level of the design. It must remain meaningful and distinct.

Some PRs include instruction programs under `apps/riscv-tests`; use those as
behavioral guidance, but each persisted test script must create its own temporary
stimulus or testbench and must not depend on files added only by the gold patch.
Do not decide outcomes by grepping RTL, reading patches or diffs, or matching an
implementation-specific signal name without executing a compile/simulation flow.

Use one complete `prepare_script`, one self-contained `test.sh`, and one distinct
self-contained `regression.sh`. Emit stable target failure/pass markers from the
dynamic run, and copy the local executor's actual results into `result.json`.
Classify missing durable tools or an incorrect epoch boundary as
`repo_template_needs_update`; classify case-specific non-reproducibility according
to the status definitions in `case-validation-contract.md`.
