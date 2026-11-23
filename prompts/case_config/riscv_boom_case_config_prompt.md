# RISC-V BOOM Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
That contract is authoritative for artifact ownership, script restrictions,
result fields and enums, status meanings, and acceptance.

## Repository Profiles

Repository: `riscv-boom/riscv-boom`

Template: `harness.repos.scala.riscv_boom:template`

Workdir: `/workspace/riscv-boom`

Select a profile from the checked-out base commit's build metadata, not from the
pull-request date:

- `legacy-jdk8` (`hwe-riscv-boom-legacy-jdk8:v1`) is for revisions whose
  `build.sbt` selects Scala 2.11 or 2.12 and which do not contain `build.sc`.
  The selected history includes early boom-template revisions with
  `ROCKETCHIP_VERSION`, later Chipyard-integrated revisions with
  `CHIPYARD.hash`, and the Scala 2.12.10/sbt 1.3.13 transition.
- `modern-jdk17` (`hwe-riscv-boom-modern-jdk17:v1`) is for revisions with
  `build.sc`, Scala 2.13, and `project/build.properties` selecting sbt 1.9.1.
  These revisions also retain a supported `build.sbt`; prefer that build unless
  the target behavior specifically requires the Mill definition.

Both images contain the full repository history and retain every selected base
under `refs/hwe/base/`. They provide Git, JDK, an sbt launcher, GCC/G++, Make,
CMake, Ninja, Autotools, Python 3, device-tree tools, Icarus Verilog, Verilator,
Z3, LLVM/Clang, and a RISC-V bare-metal GCC/binutils toolchain. The repository
itself has no submodules at the selected bases. JVM tools derive temporary Java
proxy properties from Docker-provided proxy variables during prepared-image
construction; no resolved proxy endpoint is retained in the image.

## Complete Case Preparation

A case-owned `prepare_script` replaces the profile default. It must prepare all
dependencies and generated outputs required by both persisted scripts.

The prepared-image renderer checks out the requested source tree and then
reinitializes `/workspace/riscv-boom` as a clean synthetic baseline commit before
the case-owned `prepare_script` runs. Therefore, do not require `git rev-parse
HEAD` to equal the original candidate SHA, or otherwise rely on the original Git
object identity during preparation. The renderer and executor own candidate
selection; preparation should validate the checked-out files and build metadata
without switching or resetting the target repository.

First inspect `build.sbt`, `build.sc` when present, `project/build.properties`,
`ROCKETCHIP_VERSION`, `CHIPYARD.hash`, and the CI scripts at the exact base.
There are three dependency layouts hidden behind the two durable JVM profiles:

- The earliest sources were built as a component of boom-template or the
  Berkeley hardware-development project and name a compatible Rocket Chip
  revision in `ROCKETCHIP_VERSION`.
- From late 2019 onward the README explicitly says BOOM is not self-running.
  Those revisions are normally installed at `generators/boom` inside the exact
  Chipyard revision named by `CHIPYARD.hash`.
- Scala 2.13 revisions declare Chisel and Rocket Chip artifact coordinates in
  `build.sbt`/`build.sc`; late revisions move from Chisel 3.6 coordinates to
  `org.chipsalliance` Chisel 6 and Rocket snapshot coordinates. The selected
  modern bases retain an old 2022 `CHIPYARD.hash` while their CI text refers to
  Chipyard's development branch, so that hash is not by itself proof of source
  compatibility for a 2023-2025 revision.

The same caveat applies to late-2022 Scala 2.12 bases: a stale
`CHIPYARD.hash` can point at a January-era Rocket Chip API even though the BOOM
sources have already moved to newer `Instructions32`/`CustomInstructions` and
annotated-memory interfaces. Before declaring the profile unusable, compare the
required symbols and gitlink revisions in the base's CI/development recipe and
select the source-compatible late-2022 Chipyard/Rocket epoch; never force the
advertised hash through a broad API shim.

Some legacy revisions intentionally have no `project/build.properties`. Do not
probe those target trees with the profile's fallback `sbt` launcher: a modern
launcher can create `project/build.properties` with `sbt.version=1.9.9` and then
silently force the wrong sbt epoch into a later boom-template build. Use the
exact companion project's launcher or Makefile `SBT` definition, which selects
the historical sbt and Scala versions, and verify that preparation did not add a
modern sbt pin to the target tree.

Do not assume the newest Chipyard or Rocket Chip is source compatible. Reproduce
the base revision's CI dependency epoch and initialize only companion-project
submodules needed by the chosen narrow test. Keep any companion checkout outside
`/workspace/riscv-boom`, and make its BOOM generator build from the target workdir
so the executor-applied gold patch is visible. Some historical Chipyard roots use
sbt-git/JGit to inspect their generator gitlinks; replacing an initialized
`generators/boom` gitlink directory with a symlink can make that status check fail
with `MissingObjectException`. For those revisions, preserve the initialized
submodule checkout and have each persisted script synchronize the target working
tree into it (excluding `.git`) before rebuilding, instead of replacing the
gitlink with a symlink. Dependency revision selection must never change or reset
the target repository checkout.

In particular, do not use a blanket recursive submodule update on historical
Rocket Chip trees. Their optional `riscv-torture/env` ancestry can retain a
disabled `git://github.com` URL even when torture is unrelated to the focused
test. Initialize explicit required paths such as `hardfloat`, `chisel3`, and
`firrtl` according to the exact epoch, and omit optional simulator/test trees
that the selected verification route does not use.

Chipyard's 2020-era sbt-sriracha build definitions may resolve coordinated
Chisel and FIRRTL sources through hard-coded `file:///root/workspace/...` build
URIs. When the exact companion revision uses those URIs, initialize its pinned
`tools/chisel3` and `tools/firrtl` sources and create the corresponding
case-owned `/root/workspace` mappings during preparation before loading sbt.
An `Invalid build URI` for an otherwise initialized pinned source tree means the
mapping is incomplete; it does not justify changing the declared dependency
versions.

Several 2019 Chipyard/Rocket epochs also name unpublished
`firrtl_2.12:1.2-SNAPSHOT`, `firrtl-interpreter_2.12:1.2-SNAPSHOT`,
`treadle_2.12:1.3-SNAPSHOT`, `1.4-SNAPSHOT`, or
`testchipip_2.12:1.0-020719-SNAPSHOT` coordinates. Public resolution failure is
not by itself a repository-template gap: inspect the exact companion gitlinks,
initialize the pinned FIRRTL/interpreter/Treadle/TestChipIP sources, and publish
every required module locally with that epoch's own sbt launcher before loading
Rocket Chip or Chipyard. For Chipyard epochs whose coordinated root build still
requests the TestChipIP snapshot even when the focused BOOM test does not import
it directly, publish the exact `generators/testchipip` gitlink as part of the
dependency closure rather than deleting the declared dependency. Do not replace
a snapshot with a released artifact unless its source identity and API
equivalence are established. This source build belongs in the case-owned
`prepare_script`; the repository profile already supplies JDK 8, sbt bootstrap
support, compilers, and the native libraries it needs.

Some of those companion builds also declare retired plain-HTTP Berkeley
Artifactory, Bintray, or sbt-plugin resolvers. After confirming the exact pinned
source revisions and artifact coordinates, a case may remove only resolver
entries that are demonstrably dead from its external companion checkout and
then publish the pinned sources locally. Preserve every declared dependency
version and all live resolvers, document the narrow edit in the preparation
script, and do not rewrite resolver declarations in `/workspace/riscv-boom`.

For a standalone-compatible modern revision, a typical beginning is:

```bash
test -f build.sbt
test -f project/build.properties
sbt -batch "show scalaVersion"
sbt -batch "compile"
```

When a modern source-integration route uses a pinned Rocket Chip `build.sc`,
respect that revision's Mill CLI semantics. In particular, Mill 0.11 treats
additional task selectors after `module.publishLocal` as arguments to that task;
invoke each required `cde`, Chisel, Hardfloat, Diplomacy, or Rocket
`publishLocal` target in a separate Mill command (or use an epoch-supported
cross-module selector) rather than placing several selectors in one invocation.

For the Scala 2.13.10/Chisel 3.6 mixed-v3/v4 BOOM epoch, the source-integrated
Chipyard build can place `boom/compile` output below
`generators/boom/src/target/scala-2.13/classes`, because that Chipyard project
uses `generators/boom/src` as its project base. Treat the successful sbt task as
the primary preparation signal; if checking compiled output, obtain the actual
project target from sbt or accept that verified path instead of assuming the
usual `generators/boom/target` layout.

Some modern pinned Rocket source revisions also carry an sbt Scalafix plugin
that is incompatible with the selected launcher. If a narrow external
companion build removes that plugin, remove its associated
`scalafixSemanticdb`/Scalafix build settings from the same companion checkout
as one atomic compatibility edit; leaving the settings behind makes project
loading fail before BOOM compilation. Do not alter the target checkout or its
declared Scala, Chisel, or Rocket versions.

Resolve the actual module/test class before compiling more. The modern
`edu.berkeley.cs:rocketchip_2.13:1.6.0` coordinate and later Rocket
`1.6-SNAPSHOT` components may be absent from public artifact repositories. In
that situation, reproduce a source integration compatible with the base's
declared Scala/Chisel coordinates and CI, rather than silently changing a
version or blindly using the stale `CHIPYARD.hash`. A similarly named Rocket
Git tag is not sufficient evidence: inspect its own organization, version,
Scala version, and required submodules. For legacy revisions, a successful
`sbt show scalaVersion` in the BOOM directory does not prove the Rocket/Chisel
sources required by BOOM are present.

When elaborating BOOM modules that read address-width or tile-visibility
parameters, construct a complete Rocket Chip `Parameters` stack, including
`TileVisibilityNodeKey` and any required subsystem keys from the exact epoch.
Using `BaseConfig` with those keys absent causes an early elaboration error and
does not establish the target behavior; treat it as a case-harness defect.

When a companion Chipyard simulation is necessary, prepare the smallest
Verilator target, generated test program, and toolchain in `prepare_script`.
Do not put package installation, dependency fetches, generator setup, or a broad
simulator build in `test.sh` or `regression.sh`. Keep prepared caches that are
valid in both patch states, but remove a generated build-definition cache when
the gold patch changes the corresponding sbt or Mill definition.

## Focused Dynamic Verification

Prefer the narrowest route that exposes the repaired behavior:

- A focused ScalaTest/iotesters test or elaboration of one BOOM module for
  parameter, queue, predictor, decoder, or execution-unit behavior. Match the
  imports and tester style used at the base revision; 2018-2020 APIs differ
  substantially from modern Chisel.
- A small Chisel elaboration whose emitted FIRRTL/SystemVerilog is then compiled
  or simulated. Output from the dynamic elaboration or simulator may be parsed;
  repository source text may not decide the result.
- A narrow existing unit test such as the historical register-file or integer
  multiplier tests when it exercises the changed path in both source states.
- A minimal Chipyard `sims/verilator` target and bare-metal program when the
  behavior is architectural or system-level. Use the base's configuration names
  (`SmallBoomConfig` and older `ExampleBoomSystem`/
  `ExampleBoomAndRocketSystem` names are not interchangeable).
- Dromajo, RISC-V ISA tests, or a focused Csmith seed only when the patch affects
  commit/trace or architectural execution and a smaller module-level signal is
  not credible.

Each persisted script must create temporary Scala, Verilog, C/C++, assembly,
linker, stimulus, or configuration files itself and clean them with a trap.
Force the narrow affected module to recompile when prepared incremental classes
could otherwise hide base-versus-gold source changes. Confirm that the selected
test actually ran; old sbt test runners and Make targets may return zero after
selecting no tests.

`test.sh` must observe the repaired behavior and emit distinct exact failure and
pass markers. A Scala compilation failure is not the intended base signal unless
the public API change itself is the behavior under test. Toolchain, dependency,
elaboration, unrelated assertion, timeout, and simulator failures are errors.
`regression.sh` must dynamically verify a related invariant and pass on both
states; it cannot be a no-op, a source search, or a duplicate of the target test.

## Required Matrix and Resources

The local executor must observe the following in four fresh containers built
from one case-owned prepared image:

| Stage | State | Script | Expected |
|---|---|---|---|
| `base_test` | base | `test.sh` | intended fail |
| `base_regression` | base | `regression.sh` | pass |
| `gold_test` | base plus `gold.patch` | `test.sh` | pass |
| `gold_regression` | base plus `gold.patch` | `regression.sh` | pass |

Every container uses local Docker, host networking, `/workspace/riscv-boom`, 8
CPUs, and 64 GiB. Each test-script execution must remain within 1,200 seconds.
Use the exact status definitions in
`skills/repo-template/references/case-validation-contract.md`; do
not claim `success` unless the executor reports the accepted four-stage matrix.
