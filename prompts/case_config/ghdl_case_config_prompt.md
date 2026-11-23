# GHDL Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract owns artifact ownership, script restrictions, the four-container
matrix, result fields, status meanings, and acceptance.

## Repository Profile

Repository: `ghdl/ghdl`

Template: `harness.repos.vhdl.ghdl:template`

Workdir: `/workspace/ghdl`

Use one of three profiles at the observed synthesis and GNAT compatibility
boundaries:

- `gnat7-legacy-mcode`: the two earliest candidates, PRs 251 and 753, whose
  bases predate the configurable synthesis driver; image
  `hwe-ghdl-gnat7-legacy-mcode:v1`, Ubuntu 18.04, GNAT/GCC/G++ 7.
- `gnat8-legacy-synth`: the 19 later legacy candidates whose bases accept
  `--enable-synth` but still precede GHDL commit
  `8356ea3bb4e8d0e5ad8638c3d50914b64fc360ec`; image
  `hwe-ghdl-gnat8-legacy-synth:v1`, Ubuntu 18.04, GNAT/GCC/G++ 8. Use this
  profile even for non-synthesis cases in that commit epoch.
- `gnat12-mcode`: the 26 candidates whose bases contain that fix, from PR 1666
  through PR 3234; image `hwe-ghdl-gnat12-mcode:v1`, Debian 12,
  GNAT/GCC/G++ 12.

The 47 selected candidates span January 2017 through April 2026. All 46 unique
base commits retain the root `configure` and Make build, require GNAT and GCC,
support the mcode backend on x86_64, and have no required submodules.
The late-legacy sources document that their experimental synthesis driver needs
GCC/GNAT 8.1 or newer; GNAT 7 builds it but crashes dynamically. GNAT 8.4 builds
the PR 870 base and registers `--synth`, while it cannot build the two earliest
bases. Commit `8356ea3b` (2021-02-18, `grt-signals.adb: fix access`) removes the
legacy Ada construct rejected by modern GNAT and establishes the GNAT 12
boundary. Historical testsuite, Python binding, and optional Rust manifest
changes do not require more profiles.

PR 1796's base belonged to a deleted feature branch and is not reachable from the
normal branch clone. All repository images fetch `refs/pull/1796/head`; its first
parent makes base `0259169f85689751d96b601aba6fed2338445f2d` reachable. Do not
fetch a PR head as a substitute for `gold.patch`; this fetch exists only for the
outer executor's exact base checkout.

## Complete Case Preparation

A case-owned `prepare_script` replaces the template default completely. It must
configure and build the checked-out source before either test runs. For compiler,
runtime, synthesis, VPI, and VHPI cases, begin with this pattern unless the commit
demonstrates a narrower requirement:

Set `compiler=7` for `gnat7-legacy-mcode`, `compiler=8` for
`gnat8-legacy-synth`, and `compiler=12` for `gnat12-mcode`, then use:

```bash
configure_args=(--prefix=/opt/ghdl CC="gcc-$compiler" CXX="g++-$compiler" GNATMAKE="gnatmake-$compiler")
if grep -q -- '--enable-synth)' configure; then
  configure_args+=(--enable-synth)
fi
if ./configure --help | grep -q -- '--disable-werror'; then
  configure_args+=(--disable-werror)
fi
./configure "${configure_args[@]}"
if grep -q -- '-gnatwae' Makefile; then
  make -j8 GNATFLAGS='-gnaty3befhkmr -gnatwa -aO. -gnatf -gnat05 -g -gnata'
else
  make -j8
fi
make install
./ghdl_mcode --version
```

Commits involving `pyGHDL/libghdl`, DOM, or Python APIs may need
`--enable-libghdl` plus case-specific Python dependencies. Inspect that commit's
`setup.py`, `pyproject.toml`, or requirements files and install only what the
focused dynamic check needs. Do not assume the `pyGHDL` package path exists in
2017-era commits; the older tree used `python/`.

## Rebuild After Patch Application

The prepared image contains a compiler built from the base source. The executor
applies `gold.patch` later in a fresh validation container. Both `test.sh` and
`regression.sh` must therefore run `make -j8` before exercising the compiler.
When the patch changes runtime libraries or files installed under `/opt/ghdl`,
also run `make install` in both scripts. Use `./ghdl_mcode` for the rebuilt
compiler when possible; do not validate a source fix only with the stale
`/opt/ghdl/bin/ghdl` copied during preparation.

Both scripts execute from the repository root. If invoking an existing focused
testsuite helper, export `GHDL="$PWD/ghdl_mcode"` before changing directories.
The exact harness layout varies by commit, so inspect `testsuite/testenv.sh`,
`testsuite/testsuite.sh`, and the relevant suite driver at the selected base.

For VPI/VHPI C probes created under a temporary directory, use the installed
helper `/opt/ghdl/bin/ghdl --vpi-compile ...` and `--vpi-link ...` after changing
directories; the source-tree `ghdl_mcode` helper derives its include path from
the current directory in older commits. Execute the rebuilt
`/workspace/ghdl/ghdl_mcode` for simulator behavior itself.

## Dynamic Verification Guidance

Create each VHDL design, C/VPI/VHPI driver, stimulus, and expected-output file
inside `test.sh` or `regression.sh`, normally in a fresh `/tmp` directory. Do not
depend on test files introduced by the gold patch: identical script bytes must
exercise both base and gold states.

Useful focused routes include:

- analyze, elaborate, and simulate a small self-checking VHDL design with
  `./ghdl_mcode -a`, `-e`, and `-r` or `--elab-run`;
- run `./ghdl_mcode --synth` on a small design, then analyze or simulate the
  generated netlist when the defect concerns synthesis semantics;
- compile and load a minimal VPI or VHPI C module for foreign-interface changes;
- execute a narrowly related repository testsuite helper after creating the
  target reproducer within the persisted script;
- import and execute the affected Python API against the locally built libghdl
  for Python binding or DOM behavior.

Compiler rejection, crash, or invalid synthesis output can be the observable
target when that is the reported defect. Simulation/runtime changes require an
executed design or foreign-interface driver. Diagnostic checks should assert the
documented category and semantic content without overfitting incidental wording.
The regression script must dynamically exercise a distinct, related valid design
or API invariant; it cannot only print the compiler version or duplicate the
target stimulus.

## Historical Traps

- The root build output is `ghdl_mcode`; `make install` exposes it as
  `/opt/ghdl/bin/ghdl`. Rebuild after patch application before testing.
- Commits from the late legacy period expose `--enable-synth` but default it
  off. Add it conditionally during preparation so synthesis cases do not fail
  with `unknown command --synth`; the earliest two selected bases predate the
  option. Detect the option in the parser rather than `configure --help`, because
  the legacy help text omits it.
- The January 2017 selected base hard-codes `-gnatwae` and predates configure's
  `--disable-werror`; all bases before `8356ea3b` contain an Ada construct rejected
  by modern GNAT. Use the profile assigned above, preserve the preparation
  pattern, and use the same
  explicit legacy `GNATFLAGS` override in both validation scripts when their
  incremental build sees `-gnatwae` in `Makefile`.
- `testsuite/testenv.sh` expects an explicit `GHDL` for many historical commits.
- Repository images expose unversioned `gcc`, `g++`, and `gnatmake` aliases for
  the profile compiler. Historical VPI/VHPI helpers frequently invoke `gcc`
  even when GHDL itself was configured with a versioned compiler name.
- Synthesis helpers and suite-driver names evolve across the selected history;
  inspect the selected commit instead of choosing commands from its date.
- VPI/VHPI tests need the C compiler and can depend on platform-specific link or
  shared-library flags already provided by GHDL's own command helpers.
- Python cases need a libghdl-enabled build and may have different package layouts
  or dependencies; keep that setup in the complete case-owned preparation.
- Do not initialize submodules: none of the selected bases declares a required
  submodule for the normal compiler and focused test flows.
- A patch adding only repository test files still needs an independently created,
  self-contained reproducer because the base container lacks those added files.

## Prepared Case Resources

Render every case with a case-owned image and use the supplied local executor. It
builds the prepared baseline and runs the four required stages in fresh
host-networked containers with 8 CPUs, 64 GiB memory, and `/workspace/ghdl` as the
workdir. Apply the status definitions and acceptance rules from the case contract
without redefining them here.
