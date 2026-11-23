# BlackParrot Case-Configuration Addendum

This addendum is repository-level guidance for `black-parrot/black-parrot`. The
authoritative artifact, script, result, status, and acceptance rules remain in
`skills/repo-template/references/case-validation-contract.md`.

## Profile and image

Use the explicit profile `oss-sim-riscv` and repository image
`hwe-black-parrot-oss-sim-riscv:v1`. The workdir is
`/workspace/black-parrot`.

The selected candidates span 235 rows, 221 unique base commits, and dates from
2019-01-31 through 2026-03-30. One profile is intentional: Ubuntu 24.04 with
Icarus Verilog, Verilator, GCC/G++, RISC-V ELF GCC/binutils, Make, Autotools,
CMake, Python, device-tree tools, and common HDL utilities supports the durable
open-source verification routes across all observed layouts. Commit-specific
submodule initialization and generated artifacts belong in `prepare_script`.

The source history has three layouts that affect preparation but do not require
different system-toolchain images:

- Bootstrap 2019 bases may have no root `Makefile` or `.gitmodules`. Prefer a
  focused self-contained RTL testbench and explicitly list the necessary `.v`
  sources and include directories.
- Legacy 2019-2024 bases use root `Makefile`/`Makefile.common`, historical test
  Makefile fragments, and a large `.gitmodules` set. Initialize only named
  dependencies needed by the selected test, commonly
  `external/basejump_stl`, `external/HardFloat`, or a specific program source.
  Do not run the broad `make prep` path unless the focused test truly requires
  its RISC-V toolchain, simulators, and program suites. Some 2019 commits name
  the retired `https://github.com/black-parrot/basejump_stl.git` fork; the
  profile's system Git configuration redirects that URL to the public
  `bespoke-silicon-group/basejump_stl` repository while retaining the pinned
  gitlink commit. Very old modules also default to an invalid configuration;
  instantiate or elaborate them with a valid era-appropriate configuration
  enum rather than the `e_bp_inv_cfg` default.
- Modern 2025+ bases add `Makefile.env`, `mk/`, and tool-specific directories
  such as `bp_top/verilator` and `bp_me/verilator`. Their principal RTL
  submodules are `external/basejump_stl`, `external/HardFloat`, and
  `external/bedrock`; initialize only the subset referenced by the chosen
  filelist or Make target. Full program regressions also expect compatible
  adjacent SDK/tools or a packaged simulation environment; those assets are
  not part of this RTL repository, so use a focused RTL harness unless the
  case-owned preparation explicitly provisions the compatible external
  environment.

## Verification routes

Prefer the smallest dynamic route that exposes the repaired behavior. Useful
patterns include:

```bash
iverilog -g2012 -s hwe_tb -o "$tmpdir/simv" \
  -I <needed-include-dir> "$tmpdir/hwe_tb.sv" <ordered-rtl-sources>
vvp "$tmpdir/simv"
```

```bash
verilator --binary --timing -Wno-fatal --top-module hwe_tb \
  -I<needed-include-dir> "$tmpdir/hwe_tb.sv" <ordered-rtl-sources>
./obj_dir/Vhwe_tb
```

Verilator `--lint-only -Wno-fatal` is useful as a supporting compile check, but
lint alone is insufficient when the patch changes runtime RTL behavior. For a
manageable existing regression, legacy candidates may expose testbench-specific
`Makefile.verilator` fragments, while modern candidates use targets such as
`make -C bp_top/verilator sim.verilator` or
`make -C bp_me/verilator sim.verilator` with an explicit `CFG`, `TB`, and small
test tag. Always confirm the target exists at the selected base before relying
on it.

Icarus is useful for small leaf modules, but some otherwise valid historical
BlackParrot package/enum assignments fail Icarus elaboration with an explicit
cast diagnostic before any behavioral test can run. Treat that as a harness
error, never as the intended base failure. For package- or macro-heavy RTL,
prefer a focused Verilator `--binary --timing -Wno-fatal` harness and confirm
the complete base/gold behavior locally before the single executor invocation.

The repository mixes `.v` and `.sv` eras, package/include ordering is
significant, and many leaf modules use BaseJump macros or packages. A focused
test may use small behavioral stubs for unrelated interfaces, but it must run
the actual changed RTL and observe the repaired behavior. Do not replace
execution with source, patch, or diff inspection. Full core simulations can
also require RISC-V program images, CCE microcode, Dromajo, or generated NBF
files; put every required checkout/build/generation step in `prepare_script`,
not in either persisted test script.

## Case artifacts and validation

Supply one complete `prepare_script` and exactly two self-contained persisted
scripts, `test.sh` and `regression.sh`, each with the required bash header. Each
test script must create all temporary testbench, stimulus, filelist, and output
content internally. `test.sh` must dynamically fail with the intended target
signature on the base state and pass with the target pass signature after the
gold patch. `regression.sh` must exercise a distinct, meaningful nearby
invariant and pass on both states.

The local executor owns checkout, prepared-image construction, patch
application, baseline restoration, and the four fresh-container stages:

| Stage | Script | Required outcome |
|---|---|---|
| `base_test` | `test.sh` | intended behavioral fail |
| `base_regression` | `regression.sh` | pass |
| `gold_test` | `test.sh` | pass |
| `gold_regression` | `regression.sh` | pass |

Use a case-owned prepared image and build context. Every validation container
must use local Docker, host networking, the template workdir, `8 CPU`, and
`64Gi` memory. Use status values exactly as defined in the case-validation
contract; generation without the required matrix and independent reverify is
not accepted.
