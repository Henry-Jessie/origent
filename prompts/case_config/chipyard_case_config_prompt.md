# Chipyard case-configuration addendum

Use the `repo-template` case-validation contract as the authority for
artifact ownership, forbidden operations, statuses, result fields, four fresh
containers, signatures, and acceptance. Configure exactly the supplied Chipyard PR.

## Repository and profiles

The repository is `ucb-bar/chipyard`, checked out at `/workspace/chipyard`.
The repository template is `harness.repos.scala.chipyard:template` and exposes:

| Profile | Base image / tools | Candidate epoch |
| --- | --- | --- |
| `legacy-sbt-jdk8-verilator4` | Temurin 8, sbt launcher fallback, Verilator 4.226, GNU Make, Icarus, RISC-V ELF GCC, device-tree compiler | Scala 2.12/2.13 and Verilator 3.920–4.226-era trees |
| `modern-sbt-jdk20-verilator5` | Temurin 20, sbt launcher fallback, Verilator 5.022, GNU Make, Icarus, RISC-V ELF GCC, device-tree compiler | Trees whose metadata pins Verilator 5.x, including 5.008, 5.020, and 5.022 |

Select the profile whose Verilator epoch matches the supplied base metadata, rather
than selecting solely by PR number. The legacy profile intentionally uses JDK 8
because the oldest Scala 2.12.4/sbt trees predate the JDK 11 transition; the modern
profile uses the JDK 20 epoch recorded in the repository conda requirements. The image names are
`hwe-chipyard-legacy-sbt-jdk8-verilator4:v4` and
`hwe-chipyard-modern-sbt-jdk20-verilator5:v4`.

## Build and preparation guidance

The profile preserves sbt-sriracha source integration through
`-Dsbt.sourcemode=true` in `SBT_OPTS`. Its `sourceDependency(...)` declarations
otherwise choose binary artifacts, including unpublished snapshots. Keep that
property when using a different launcher, and preserve inherited SBT options.
The core-submodule helper maps the selected Chisel/FIRRTL source layout into
the plugin's native `/root/workspace` directory. Source mode does not replace
dependencies declared directly inside those upstream builds; prepare those at
their pinned revisions when required.

Chipyard combines Scala/JVM elaboration (sbt), Make-driven RTL generation, and
Verilator simulation. The repository has several historical layouts: the 2019 tree
has top-level `rocket-chip` and `testchipip` submodules; later trees use
`generators/rocket-chip` and `generators/testchipip`, and modern trees add many
optional generator gitlinks. The case-owned `prepare_script` must perform all
commit-specific setup after checkout. When the selected case needs nested sources,
run `git submodule sync --recursive` followed by a targeted, non-recursive
`git submodule update --init --jobs 8 -- <paths>` while the superproject Git metadata
is still present. If a selected submodule has its own required `.gitmodules`, enter
that submodule and initialize only its named dependency paths separately. Initialize
only paths needed by the selected config,
changed gitlinks, or the focused test; do not build every optional FPGA/toolchain
submodule by default. Do not switch/reset commits or read/apply `gold.patch` in the
preparation script.

The literal `git submodule update --recursive` form is forbidden in case preparation:
it pulls unrelated historical workloads and unreachable git:// dependencies. Search
the complete preparation script for `--recursive` before running the executor; only
the harmless `git submodule sync --recursive` is allowed, and every update must name
an explicit path without `--recursive`.

The template's `/usr/local/bin/hwe-chipyard-init-core-submodules` helper owns the
global GitHub SSH-to-HTTPS URL rewrites. Do not repeat `git config --global
url.https://github.com/.insteadOf ...` in a case script; Git stores these rewrites as
multi-valued keys and a second non-additive assignment can abort preparation.

The local executor applies the supplied superproject `gold.patch` after preparation;
it does not fetch or check out new external contents named only by a changed submodule
gitlink. Inspect gitlink changes while designing the case. If the intended gold
behavior requires a bumped submodule revision whose source is not included in the
patch, prefer a valid verification route that does not depend on that revision. If
none exists, the supplied patch is incomplete under the local-validation artifact
boundary and the case is a `task_quality_issue`, not a missing repository-profile
capability. Do not make a test inspect the Git index or patch to choose a submodule
revision, and do not report the unchanged prepared submodule contents as
`repo_template_needs_update`.

For 2020-era `sims/verilator` Make flows, inspect `common.mk` before choosing the
focused target. Some trees unconditionally include `generators/ariane/ariane.mk`
(and may include other generator `.mk` files); initialize each included gitlink that
the selected `make ... firrtl` or simulator target actually parses, including
`generators/ariane` when present. A missing included `.mk` file is a preparation
failure, not a target-level base failure.

The earliest 2019 trees may pin unpublished cross-built snapshots such as
`edu.berkeley.cs:firrtl_2.11:1.2-SNAPSHOT` and Chisel `3.2-SNAPSHOT`. For those
commits, initializing the nested `rocket-chip/firrtl` and `rocket-chip/chisel3`
sources is not sufficient: the case-owned `prepare_script` must publish the
required local cross versions before loading the aggregate Chipyard build (for
example, run `sbt "+publishLocal"` in FIRRTL, then in Chisel, before the root
elaboration). Derive the exact order and versions from the checked-out nested
`build.sbt`; do not assume public snapshot repositories still retain them.

For the 2019 FireSim/Golden-Gate epoch, never pass `-batch` or `--batch` to the
bundled SBT launcher. Use separate quoted SBT commands (for example,
`sbt "project firechip" "runMain ..."`) so the launcher does not parse `-batch`
as an SBT shell command. Remove only the obsolete
`scalasbt.artifactoryonline.com` resolver line when it causes repeated 502s.

Some 2020 aggregate builds instead expect the checked-out `tools/firrtl` source
to have produced `lib/firrtl.jar` before projects such as HardFloat, Treadle, and
FIRRTL Interpreter compile. Follow that commit's `tools/firrtl/Makefile` and run
its narrow `build-scala` target before the root generator when this jar is an
input. These builds can also contain an obsolete
`scalasbt.artifactoryonline.com` resolver; remove only that dead resolver line in
the case-owned `prepare_script` so the remaining Maven/SBT repositories can be
used.

Use the repository's own `build.sbt`, `project/build.properties`, `common.mk`, and
`variables.mk` to identify the epoch. The launcher at `/usr/local/bin/sbt` prefers a
commit-bundled launcher (`scripts/sbt-launch.jar`, `generators/rocket-chip/sbt-launch.jar`,
or the 2019 `rocket-chip/sbt-launch.jar`) and otherwise uses the prepared launcher.
Typical preparation checks are:

```bash
java -version
verilator --version
sbt "show scalaVersion"
```

Invoke this repository's launcher as `sbt "<command>"`. Do not pass `-batch`,
`--batch`, `-error`, or `--error`: several historical bundled launchers parse these
shell-wrapper options as SBT commands and fail after the project has loaded.
Before starting the one-shot executor, search all three case scripts for
these forms and remove them; this prohibition also applies to preparation and
warm-up commands.
Historical Chipyard builds are multi-project SBT builds: `example.Generator` is
owned by the `example` subproject, so invoke it as
`sbt "project example" "runMain example.Generator ..."` (or use the equivalent
project for the selected generator) rather than running `runMain` from the root.

For a focused dynamic route, prefer a small Scala elaboration or an existing
`generators/*/src/test/scala` test, or a narrow Verilator target under `sims/verilator`.
Later software-backed tests can compile a small RISC-V program with
`riscv64-unknown-elf-gcc` and run the generated simulator. Keep build outputs in the
container workspace and avoid relying on host files, FPGA hardware, VCS/Xcelium, or
FireSim services. If a test requires a non-core gitlink, initialize that exact path
in `prepare_script` and record why.

Scala compilation alone does not stage runtime assets used by elaboration.
When the selected configuration loads a boot ROM through `BootROMParams`, use
the revision's native Make target or checked-in boot-ROM resource and preserve
the path relative to the elaborator's working directory. Do not substitute an
empty/dummy ROM or change the configuration merely to bypass a missing file.

## Script requirements

Persist exactly `prepare_script`, `test.sh`, and `regression.sh` in the case artifact.
Both test scripts must be self-contained (`#!/usr/bin/env bash`, `set -euo pipefail`),
create temporary stimuli/configuration internally, execute a real compile,
elaboration, simulation, formal check, or software run, and use exit status plus
observable behavior. `test.sh` must fail on the unpatched base for the intended
behavior and pass with the supplied patch. `regression.sh` must be a separate,
meaningful related check that passes on both states; it cannot be a no-op or a copy of
`test.sh`. Do not inspect source text, diffs, task metadata, or patch files to decide
the result, and do not invoke git patch/reset/checkout operations in either test.

Emit stable, semantic signatures (not incidental warning formatting) when practical,
for example `CHIPYARD_TARGET_FAIL` and `CHIPYARD_TARGET_PASS`, and pass those exact
strings to the local executor. Each script must finish within 1,200 seconds.

The local executor owns base checkout restoration, gold patch application, prepared
image rendering/building, and all four fresh host-network containers with 8 CPUs,
64 GiB memory, and a 2,048-PID limit. Do not reuse containers or perform shared Docker
cleanup. A case is accepted only when preparation passes and the matrix is exactly:

```text
base_test=fail, base_regression=pass,
gold_test=pass, gold_regression=pass
```

Use the status definitions and complete `result.json` schema in
`references/case-validation-contract.md`; generation-only success is not accepted
without independent local-Docker reverify.
