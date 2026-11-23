# pulp-platform/axi Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract remains authoritative for artifact ownership, script restrictions,
the four-container matrix, result fields, status meanings, and acceptance.

## Repository profile

Repository: `pulp-platform/axi`

Template: `harness.repos.systemverilog.axi:template`

Workdir: `/workspace/axi`

Use the single `bender-v032-verilator5` profile for every selected commit:

- repository image: `hwe-axi-bender-v032-verilator5:v1`
- base system: Ubuntu 24.04
- dependency manager: Bender 0.32.1
- primary simulator: Verilator 5.032 under `/opt/verilator-5.032`
- other available tools: GCC/G++ 13, Make 4.3, Python 3.12, Icarus
  Verilog 12, and Yosys 0.33

The 2019--2025 candidate history has `Bender.yml` throughout. `axi.core`
appears later and the root Makefile appears in 2022, but neither transition
requires another toolchain profile. The repository has no submodules. The base
image contains full history and explicitly fetches the PR 113, 118, and 124
objects whose supplied bases are not ancestors of `origin/master`.

## Complete case preparation

A case-owned `prepare_script` replaces the profile default completely. It must
therefore resolve the checked-out commit's dependencies itself. Historical
Bender manifests use bare semver values that a current resolver otherwise
treats as compatible ranges. Exact-pin the declared `common_cells` and
`common_verification` versions before checkout:

```bash
manifest_backup="$(mktemp)"
trap 'rm -f "$manifest_backup"' EXIT
cp Bender.yml "$manifest_backup"
sed -i -E \
  '/^[[:space:]]+(common_cells|common_verification):/ s/version: ([0-9]+\.[0-9]+\.[0-9]+)/version: "=\1"/' \
  Bender.yml
# Some historical commits have no Bender.lock.  Complete version resolution
# before materializing the dependency tree, and serialize cold Git fetches to
# avoid Bender 0.32.1 selecting a transitive manifest from the wrong tag.
bender --git-throttle 1 update
bender sources > /tmp/axi-bender-sources.txt
test -s /tmp/axi-bender-sources.txt
cp "$manifest_backup" Bender.yml
```

Do not exact-pin `tech_cells_generic`. Manifests that declare 0.2.2 coexist
with `common_cells` releases requiring a newer compatible 0.2.x version; Bender
0.32.1 correctly resolves 0.2.14 when that direct constraint remains a range.
Restore the original manifest after dependency resolution and checkout so preparation-only
pinning does not conflict with a gold patch that legitimately edits
`Bender.yml`; keep the resolved `.bender` dependency tree in the snapshot.
The profile probes resolved the oldest selected era to `common_cells` 1.10.0
and `tech_cells_generic` 0.1.16, a middle era to `common_cells` 1.21.0,
`common_verification` 0.2.0, and `tech_cells_generic` 0.2.14, and the recent era
to 1.37.0, 0.2.5, and 0.2.14 respectively.

There is one branch-era dependency exception. If either the selected base RTL
or the gold change uses `cf_math_pkg::idx_width` while `Bender.yml` declares
`common_cells` 1.16.x, resolve `common_cells` exactly at 1.19.0 for the
dependency checkout; that is the first compatible release providing
`idx_width`. The decision belongs to case authoring after inspecting the
allowed base and gold inputs. Hardcode the selected version in the case-owned
preparation script, which must not read `gold.patch` itself, and still restore
the original manifest before the prepared snapshot. Do not advance these
historical cases to an unconstrained latest `common_cells`, because later APIs
are not compatible with every selected AXI snapshot.

Put any additional generated files or commit-specific dependency setup in the
same preparation script. Do not check out or reset commits, inspect or apply
`gold.patch`, or precompute the pass/fail decision there.

## Dynamic verification guidance

Most cases should use a focused self-contained SystemVerilog testbench created
inside `test.sh` or `regression.sh`. Generate an exact Verilator source list for
the checked-out commit with one of these patterns:

```bash
bender script verilator -t synthesis > "$tmpdir/files.f"
bender script verilator -t synthesis -t synth_test > "$tmpdir/files.f"
```

Then compile and execute a named top rather than linting an unparameterized set
of unrelated modules:

```bash
verilator --binary --timing --assert -Wno-fatal \
  --top-module hwe_tb --Mdir "$tmpdir/obj" \
  -f "$tmpdir/files.f" "$tmpdir/hwe_tb.sv"
"$tmpdir/obj/Vhwe_tb"
```

Inspect the selected commit's `Bender.yml` before choosing targets. The oldest
snapshots do not classify `test/synth_bench.sv` under `synth_test`, whereas
post-2021 snapshots generally provide `scripts/run_verilator.sh` and
`test/axi_synth_bench.sv`. An explicit package-only or module-only source list
is often faster and more reliable for a narrow behavior. Always supply a
specific top module: broad source-list lint can infer meaningless default
parameters, multiple tops, and failures unrelated to the candidate.

Verilator is the preferred open-source route for interfaces, packed structs,
type parameters, assertions, timing, and the repository's modern
SystemVerilog. Icarus can be useful for small language subsets but does not
cover many repository testbench constructs. Yosys can support a focused
synthesis or formal invariant when simulation is not the clearest behavior.

The root Makefile and `scripts/run_vsim.sh` primarily target proprietary
Questa/ModelSim, and `scripts/synth.sh` expects a proprietary synthesis flow.
Those tools are not in the profile. Do not invoke the aggregate Make targets
blindly or classify their absence as the intended base failure. Reproduce the
focused behavior with the available open-source tools when valid; otherwise
use the contract's evidence-backed non-success status.

The executor applies `gold.patch` after preparation in a fresh container.
Consequently each persisted script must compile or elaborate the current tree
when the patch changes RTL used by its test. A binary built only during
preparation still represents the base source and cannot demonstrate the fix.
Use `-Wno-fatal` deliberately for historical width/style warnings, while
making the behavioral assertion and stable HWE marker control the exit status.

## Case-construction traps

- The selected candidates do not supply separate `test_patch` artifacts.
  Existing gold-added or modified tests are intent evidence, not files that an
  identical base/gold script may assume already exist.
- Some oldest repository synthesis benches are stale against their own base
  RTL. A broad bench or lint failure is not a valid target signal unless the
  sourced PR specifically repairs that compile or elaboration behavior.
- Historical class-based drivers in `axi_test` and the `AXI_*_DV` interfaces
  use virtual-interface assignments that Verilator 5.032 does not implement;
  Icarus does not provide a viable replacement for that DV stack. If the
  candidate's only observable behavior is inside that proprietary-simulator
  testbench layer and no equivalent focused open-source dynamic check exists,
  report the evidence-backed `uncreatable` status. The absence of an available
  proprietary simulator is external infrastructure, not by itself a request
  for another ordinary repository profile.
- Treat a compile failure as an intended base result only for an actual public
  language/API, synthesis, or elaboration defect repaired by the patch. A
  missing newly added module, unrelated warning, unsupported proprietary test,
  dependency error, or malformed test is an error or task-quality issue.
- The AXI package, channel typedef macros under `include/axi`, and Bender's
  dependency-ordered file list are useful for small executable tests. Keep AXI
  handshakes clocked and check observable outputs; do not infer behavior from
  source text.
- A meaningful regression should exercise a related package invariant,
  unaffected channel/configuration, or matched/mismatched transaction path. It
  cannot duplicate the target stimulus or merely report tool versions.
- Create all temporary testbenches, file lists, object directories, stimuli,
  and generated logs within the executing script, normally below `mktemp -d`,
  and remove them with a trap.

## Contract and resources

Write one complete `prepare_script` and exactly two persisted self-contained
scripts, `test.sh` and `regression.sh`. The required matrix is base test =
intended fail, base regression = pass, gold test = pass, and gold regression =
pass. Every stage must use the same case-owned prepared image but a fresh local
Docker container at `/workspace/axi` with host networking, 8 CPUs, and 64 GiB.

Apply the status definitions and complete result schema directly from
`skills/repo-template/references/case-validation-contract.md`.
In particular, preparation or infrastructure failures are not successful
fail-to-pass signals, and generation-only results are not accepted without
independent four-container reverify.
