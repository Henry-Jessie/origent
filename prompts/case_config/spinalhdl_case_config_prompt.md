# SpinalHDL Case-Configuration Addendum

This addendum applies only to `SpinalHDL/SpinalHDL`. The common Case prompt and
`skills/repo-template/references/case-validation-contract.md` remain
authoritative for artifact ownership, result fields, status meanings, and the
four-stage acceptance contract.

## Profiles and selection

The template import is `harness.repos.scala.spinalhdl:template`. Both profiles
use `/workspace/spinalhdl` and contain a full-history clone.

### `legacy-sbt-jdk8`

- Image: `hwe-spinalhdl-legacy-sbt-jdk8:v1`
- Base: `eclipse-temurin:8-jdk-jammy`
- Selected scope: 117 candidate rows.
- Use when the first/default Scala compiler is 2.11.x, including old
  project-defined sbt trees and later sbt/Mill trees that retain Scala 2.11 as
  their default compiler.

### `modern-sbt-mill-jdk17`

- Image: `hwe-spinalhdl-modern-sbt-mill-jdk17:v1`
- Base: `eclipse-temurin:17-jdk-jammy`
- Selected scope: 70 candidate rows.
- Use when the first/default Scala compiler is 2.12.18. This profile covers
  sbt 1.6/1.10 and the `build.sc` to `build.mill` transition.

Determine the first compiler from the checked-out build metadata. Historical
trees use one of these forms:

```text
project/Version.scala: val compiler = "2.11.x"
project/Version.scala: val compilers = List("2.11.x", ...)
project/Version.scala: val compilers = List("2.12.18", ...)
project/version.conf:  compilers = ["2.12.18", ...]
```

Inspect those files at `base_sha`; do not select a profile from PR number or
date. Do not invent another Profile inside a Case.

## Repository tooling

Both images provide Git, GCC/G++, Python 3, cocotb 1.8.1, Icarus Verilog,
Verilator 4.218, GHDL, Yosys, SymbiYosys, Z3, Boolector, sbt, and a
version-aware Mill launcher. The Verilator version is pinned because older
Jammy packages cannot compile later SpinalSim wrappers.

The template chooses the sbt launcher version from
`project/build.properties`. For Mill it reads `.mill-version` or historical
`.mill_version`; use Mill only when the selected tree already has a clear Mill
target. Sbt remains available throughout the selected history and is normally
the simpler cross-epoch route.

## Complete case preparation

The case-owned `prepare_script` must leave the selected baseline ready for both
test scripts. Keep dependency resolution, test compilation, generated build
metadata, and exact submodule initialization in preparation. Do not apply the
gold patch or put dependency installation in `test.sh` or `regression.sh`.

For trees with a top-level `build.sbt`, begin with focused sbt discovery and
compilation, for example:

```bash
sbt "show scalaVersion"
sbt "tester/Test/compile"
```

Old trees without a top-level `build.sbt` use their project-defined tester:

```bash
sbt "project SpinalHDL-tester" "test:compile"
```

The template initializes historical submodules for those old layouts. Inspect
the selected commit before adding any further submodule initialization.

Some early builds declare `net.liftweb:lift-json` as `latest.release`, whose
current release is source-incompatible. Only when the checked-out build has
that declaration, persist the compatible build-wide override during
preparation:

```bash
mkdir -p /root/.sbt/0.13
printf '%s\n' \
  'dependencyOverrides in ThisBuild += "net.liftweb" %% "lift-json" % "2.6.3"' \
  > /root/.sbt/0.13/spinalhdl-hwe.sbt
```

Use the image-provided `sbt` command directly. Do not pass shell-wrapper-only
flags such as `-batch` or `-no-colors`. The image already disables supershell,
formatted logging, and broad test parallelism.

## Focused dynamic verification

Prefer the smallest executable route that exercises the changed behavior:

- a temporary ScalaTest suite that elaborates a small `Component` and checks
  an observable diagnostic or generated RTL property;
- a focused existing suite or test selected with `tester/testOnly`;
- a temporary SpinalSim component for cycle-accurate stream, bus, state, or
  handshake behavior;
- compilation and simulation of generated RTL with Icarus, Verilator, or GHDL;
- a focused formal proof when the affected subsystem already has a bounded
  SymbiYosys route.

Temporary Scala sources, testbenches, stimuli, and configuration must be
created by the script and removed with a trap. A temporary suite may live under
the repository test source tree inside its fresh container, but it must be
removed before exit. Do not copy a gold-added upstream test into the checkout.

Use an exact ScalaTest selector. Prefer a machine-safe temporary test name and
pass it as one argument. A `-z` substring may select several tests, so verify
that the selector is unique. For an existing name containing spaces, preserve
it as one ScalaTest argument.

When the target is an expected elaboration or simulation failure, distinguish
the intended diagnostic from compiler, dependency, or simulator failures. If
Scala code catches an exception, either emit a deterministic target marker from
the catch or print and check the caught diagnostic. Do not suppress a
diagnostic and later require text that the dynamic run never emitted.

Choose a regression from the same subsystem while keeping it behaviorally
distinct from the target. The regression must not depend on a symbol or API
introduced by the gold patch.

Each fresh base or gold container must invoke the selected sbt or Mill target.
This ensures a gold patch that changes Scala sources or build definitions is
recompiled before the dynamic check. Do not execute a stale binary or cached
generated RTL without invoking the build tool after patch application.

Use runtime output and exit status as the oracle. Do not inspect repository
source text, `gold.patch`, Git differences, or task metadata to decide the
result.

## Historical constraints

- The earliest selected trees use sbt 0.13, Scala 2.11.6, and project-defined
  builds without a top-level `build.sbt`.
- Middle trees use sbt 1.2 through 1.6 with Scala 2.11.12; some also expose
  `build.sc` and historical Mill version files.
- Modern trees default to Scala 2.12.18; later commits move from `build.sc` to
  `build.mill` while retaining sbt support.
- Old cocotb tests use obsolete Python APIs and Makefile conventions. Prefer a
  Scala elaboration or SpinalSim route unless the case genuinely targets
  cocotb behavior.
- Broad simulator and formal suites are expensive. Use exact test selection
  and stay within the 1,200-second stage allowance.
- Remove only task-local simulation or temporary test paths. Do not delete
  shared workspace, dependency, or tool caches.

## Required matrix

Render a case-owned prepared image from the selected repository image. Every
stage runs in a fresh local Docker container with host networking,
`/workspace/spinalhdl`, 8 CPUs, and 64 GiB:

| Stage | Required result |
|---|---|
| `base_test` | intended target failure with exact signature |
| `base_regression` | pass |
| `gold_test` | pass with exact signature |
| `gold_regression` | pass |

Compilation, dependency, test-selection, or simulator failures are `error`,
unless that exact user-visible failure is the intended target behavior. Report
`success` only when the supplied local executor records the complete accepted
matrix and all referenced logs support it. Independent local-Docker reverify is
required after mechanical acceptance.
