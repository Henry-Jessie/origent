# Clash Compiler Case-Configuration Addendum

Use this addendum with `prompts/case_config/common_case_config_prompt.md` and the
authoritative status definitions in
`skills/repo-template/references/case-validation-contract.md`.

## Repository Profile

Use the explicit profile `stack-cabal-multighc` for every selected Clash case.
The repository-level image is `hwe-clash-compiler-stack-cabal:v1`, and its
workdir is `/workspace/clash-compiler`.

The selected candidate history runs from 2017 through 2026. Checked-in
`stack.yaml` files span LTS 8, 13, 14, 15, 17, 18, 19, 22, and 24 snapshots;
an intervening 2018 to early-2019 layout uses `cabal.project` without
`stack.yaml`. The single profile contains pinned Stack plus GHCup/Cabal and a
GHC 8.2.2 fallback, so these are dependency-layout branches within one durable
environment rather than separate images. Historical `.gitmodules` files are
handled during prepared checkout; do not repeat checkout or submodule policy in
the case scripts.

## Build and Verification Map

- Prefer the checked-in `stack.yaml` whenever present. Let Stack install the
  resolver-selected GHC. Typical preparation begins with `stack setup`, then a
  focused `stack build` or `stack build --only-dependencies` for the packages
  needed by both scripts.
- For a tree with `cabal.project` but no `stack.yaml`, use the image's GHC 8.2.2
  and Cabal. Early `cabal.project.freeze` files can pin GHC 8.2.1 exactly even
  though upstream CI tested with GHC 8.2.2; remove that generated freeze in the
  case-owned `prepare_script`. Some of these projects also declare the retired
  `head.hackage.haskell.org` repository; comment out only that repository block,
  retain the main Hackage `index-state`, run `cabal v2-update`, and prepare only
  the packages needed by the tests. Late-2018 projects may also use bare
  `flags: cosim` or `flags: debug`; modern Cabal requires `+cosim` or `+debug`
  in those package stanzas. Disable the historical project-wide
  `documentation: True` setting for focused Case preparation; otherwise Cabal
  builds Haddock for the complete dependency graph.
- Package names commonly include `clash-prelude`, `clash-lib`, `clash-ghc`, and
  `clash-testsuite`. The testsuite lives under `testsuite/` in older trees and
  `tests/` in newer trees. Do not assume one directory name without checking
  the selected base commit.
- Unit and property tests are exposed by package test suites. Compiler and HDL
  regressions are driven by the `clash-testsuite` executable. Inspect that
  revision's Cabal files and `--help` output before selecting a filter.
- Open-source dynamic routes available in the image include GHDL, Icarus
  Verilog, Verilator, Yosys, and Z3. Exclude ModelSim, Vivado, or other
  proprietary backends when a historical testsuite enables them by default.

Useful focused patterns include:

```bash
stack build clash-prelude clash-lib clash-ghc clash-testsuite --jobs 8
stack exec -- clash-testsuite --hide-successes -p '<focused-pattern>' \
  --no-modelsim --no-vivado
cabal v2-build clash-prelude clash-lib clash-ghc clash-testsuite --jobs=8
cabal v2-run clash-testsuite -- --hide-successes -p '<focused-pattern>' \
  --no-modelsim --no-vivado
```

Flags and executable names changed over the history. Treat these as patterns,
not blind commands. Use the smallest observed command that exercises the target
behavior. For library-facing behavior, a self-contained script may create a
temporary Haskell program and execute it through `stack exec` or `cabal
v2-exec`. On the GHC 8.2/Cabal-era trees, the verified form is `cabal v2-exec
-- runghc "$probe"`; do not add a `-package clash-prelude` argument unless its
placement has been tested with that revision's `runghc`, which can otherwise
interpret the package name as the input script. For generated-HDL behavior,
create the Clash source and any HDL testbench under a temporary directory, run
the real Clash compiler, and compile or simulate its output with the appropriate
open-source tool. Derive the testbench connection list from the generated
top-level module declaration and prefer named ports; top-entity clock, reset,
enable, and data ports vary across revisions, so do not assume a two-port module.

## Case-Owned Preparation and Scripts

The `prepare_script` must be complete for the selected commit and must prepare
everything shared by base and gold tests. Keep dependency resolution, local
package builds, generated setup, and any revision-specific Cabal adjustment in
that script. Do not put installation, checkout, patch application, retries, or
broad dependency setup in `test.sh` or `regression.sh`.

Both persisted test scripts must be self-contained and begin with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

Create temporary Haskell modules, Clash designs, HDL testbenches, stimuli, and
configuration inside each script and clean them with a shell trap. Derive the
result from compilation, Haskell execution, Clash elaboration, HDL simulation,
or formal execution. Do not decide from repository source text. The regression
must exercise related behavior that is distinct from the repaired target.

Old source trees can expose modern-host incompatibilities, stale Hackage
freezes, package-name changes, different testsuite filters, and tests that try
proprietary simulators. Resolve commit-specific instances in `prepare_script`
or the focused command; report a genuinely durable missing system capability as
`repo_template_needs_update` according to the contract.

## Required Validation

Use a case-owned prepared image and the supplied local executor. It must run
`base_test`, `base_regression`, `gold_test`, and `gold_regression` in four fresh
host-network containers, each with 8 CPU and 64 GiB. The required matrix is base
target fail, base regression pass, gold target pass, and gold regression pass.
Generation alone is not acceptance; preserve the exact scripts and signatures,
then require independent local-Docker reverify. Use the contract's status and
failure enums without redefining or weakening them here.
