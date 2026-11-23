# Gemmini Case-Configuration Addendum

Use this addendum together with `skills/repo-template/SKILL.md`
and the authoritative `references/case-validation-contract.md`. The contract
defines artifact ownership, script restrictions, result fields and statuses, the
four-container matrix, and acceptance; do not weaken those rules here.

## Repository and profile

Repository: `ucb-bar/gemmini`  
Template: `harness.repos.scala.gemmini:template`  
Workdir: `/workspace/gemmini`  
Profile: `sbt-jdk8` (`hwe-gemmini-sbt-jdk8:v10`)

All supplied candidates use an SBT build and Scala 2.12 or 2.13. The image
provides JDK 8, the revision-pinned SBT launcher (`project/build.properties`),
Verilator, Icarus, a RISC-V GCC toolchain, C/C++ build tools, and common
Chipyard native dependencies. Select `sbt-jdk8` by inspecting the checked-out
base; do not add a case profile or choose from PR date. The repository template
retains every selected Gemmini base under `refs/hwe/base/<sha>` and the distinct
Chipyard commits under `refs/hwe/gemmini/<sha>`.

## Dependency epochs and preparation

Gemmini's historical standalone `build.sbt` files are not self-sufficient for
RTL tests. Older trees use Scala 2.12.4/Chisel 3.1.x, middle trees use Scala
2.12.10/Chisel 3.4.x and published Rocket Chip, and recent trees use Scala
2.13.10/Chisel 3.5--3.6 while referring to Rocket Chip snapshots that are not
reliably published. Most revisions contain `CHIPYARD.hash` and expect the exact
Chipyard checkout plus Rocket Chip, HardFloat, TestChipIP, Chisel, FIRRTL and
Treadle submodules.

The profile image includes `/opt/chipyard` and
`/usr/local/bin/hwe-gemmini-chipyard`. Before either profile-default or
case-owned preparation runs, the template reads `CHIPYARD.hash` and invokes:

```bash
/usr/local/bin/hwe-gemmini-chipyard /workspace/gemmini
```

when that file exists. The helper checks out the pinned Chipyard commit,
initializes only relevant dependency submodules, and links Gemmini as
`generators/gemmini`. The case-owned script must verify and use this prepared
tree; do not invoke the helper a second time, run a recursive submodule update,
reset or switch Gemmini commits, or apply a patch. Checkout and patch application
belong to the local executor. The helper also supplies compatibility links under
`/root/workspace` for historical Chipyard SBT project references; do not recreate
those links in the case script.
For revisions without `CHIPYARD.hash`, the template does not choose a companion
revision. Inspect that revision's build definitions and CI dependency evidence.
If the focused test needs Chipyard, invoke the helper once from the case-owned
preparation with an explicit source-compatible commit as its second argument.
Standalone focused modules that do not need Rocket Chip require no Chipyard
checkout. Retain the revision's SBT coordinates and keep preparation scoped.
Some early trees omit Rocket Chip/HardFloat from `build.sbt`; compiling the complete
source tree therefore produces unrelated missing-API errors. Restrict SBT's
Compile/Test sources to the focused module under test. Use the supplied patched
3.1.8 artifact for this dependency epoch as described below; do not edit the
target build or its source to work around the library's macro defect.
SBT 1.1.1's incremental compiler rejects relative entries in
`Compile / unmanagedSources` and `Test / unmanagedSources`. Any focused source
override must therefore use absolute `File` objects, for example
`file("src/main/scala/gemmini/Arithmetic.scala").getAbsoluteFile`; do the same
for a temporary test source. A relative `file("src/...")` entry is a preparation
error and must not be used.

The image publishes Chisel 3.1.8 for Scala 2.12.4 with upstream macro fix
`277b3979912db443aef4e1aad741ac2b3c07f42f` backported to the dependency.
Unmodified Chisel 3.1.x declares `toBools()` as a macro but misspells the
implementation it expands to, causing `do_toBools` compilation errors.
For the early 3.1.x Gemmini epoch, select the supplied local artifact with
`-Dchisel3Version=3.1.8`; the previously suggested 3.1.0 override does not fix
this upstream bug. Do not rewrite Gemmini's `toBools()` calls or move it to a
modern Chisel API.

Keep the binary dependency pair consistent. The published iotesters 1.2.10
POM selects Chisel 3.1.8 and FIRRTL/interpreter 1.1.7, within the early tree's
declared 1.2.x range. Iotesters 1.2.0 was built against FIRRTL 1.1.0 and can
raise `NoSuchMethodError` when mixed with the later FIRRTL execution options.

For every Chipyard-backed tree, run SBT from `/opt/chipyard` and select its
`gemmini` project, using the spelling exposed by `sbt projects` at that exact
Chipyard commit (for example `sbt "gemmini/Test/compile"`). Do not run the
standalone `/workspace/gemmini` build for these revisions: its published Rocket
Chip coordinate is binary-incompatible or unavailable even though the
source-integrated Chipyard project is usable.

The profile sets `-Dsbt.sourcemode=true` in `SBT_OPTS` for sbt-sriracha's native
source integration. Without it, `sourceDependency(...)` selects Maven binaries
even when the exact source checkout exists. Preserve the inherited SBT options;
direct Java/alternate launcher calls must keep the source-mode property.
For source-integrated epochs, the helper excludes Chisel's own test-only
Treadle dependency, queries the pinned FIRRTL source's actual version, and
publishes that exact FIRRTL source locally. The provided `sbt` wrapper reads
`/opt/repoenv/firrtl-version` in preparation and in every fresh test stage.
Use that wrapper and preserve its defaults. Do not republish or relabel
TestChipIP/Treadle/SiFive snapshots to compensate for disabled source mode,
and do not edit Gemmini source to fit a different library API. Any additional
Case-specific dependency must retain the source identity and declared epoch.

Preparation must verify `build.sbt` and `project/build.properties`, preserve the
checked-in Scala/SBT versions, and compile only the module needed by both test
scripts (for example `gemmini/Compile/compile` for a source-integrated build).
When the persisted scripts generate their own Scala tests, do not warm up with
the entire historical `Test/compile`: unrelated checked-in tests can reference
obsolete APIs. Each script should select its own generated `Test / sources`
before compiling/running that test. Do not modify or delete repository tests.
The oldest pinned SBT 1.1.1 treats `-batch` as an SBT command and fails with
`Expected ';'`; do not pass `-batch` to that launcher (newer SBT invocations may
use it only when confirmed supported).
Do not substitute a modern Chisel/Rocket Chip release, edit build definitions,
or hide ordinary compiler errors. Historical submodules are intentionally not
initialized in the normalized host clone; all such work belongs in the
case-owned preparation script and prepared image.

## Focused verification guidance

Prefer a small existing Gemmini Chisel/iotesters test or a temporary focused
Scala test created by each persisted script. Relevant tests include
`PipelineTest`, `MeshWithDelaysUnitTest`, `DMACommandTrackerTest`,
`TransposerUnitTest`, and `HeaderGenerationUnitTest`; inspect the selected base
to choose the matching API and package. Select a backend exposed by the pinned
iotesters version: the early 1.2.0 release supports the FIRRTL interpreter but
does not expose Treadle. Later epochs may use Treadle; Verilator is available
when the generated code and historical Chisel version support it.
A useful route is a project-qualified SBT `testOnly` or a
small elaboration/BasicTester that observes the changed hardware behavior.

`test.sh` and `regression.sh` must each create any temporary Scala/HDL/stimulus
files internally, run a real compile/elaboration/simulation, and use exit status
plus explicit target markers. The target test must fail on the unpatched base
for the intended behavioral reason and pass after `gold.patch`; compilation or
dependency failures unrelated to the change are errors, not an intended fail.
The regression must exercise a distinct, related invariant and pass on both
states. Avoid source searches, diffs, repository status, patch operations,
persisted auxiliary files, broad full-suite runs, and gold-specific
implementation details. Keep each script below the contract's 1,200-second
limit.

## Required case execution

Persist exactly `prepare_script`, `test.sh`, and `regression.sh` in the case
result. The local executor renders a case-owned prepared image from this
profile, applies `gold.patch`, and runs `base_test`, `base_regression`,
`gold_test`, and `gold_regression` in four fresh containers using host
networking, `/workspace/gemmini`, 8 CPUs, 64 GiB RAM, and the contract's PID
limit. Record all required fields and logs in `result.json`; use status and
stage values exactly as defined by the case-validation contract. A generated
case is accepted only when preparation passes and the complete fail/pass matrix
is independently reverified.
