# Chisel Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract defines artifact ownership, script restrictions, the four-container
matrix, result fields, status meanings, and acceptance.

## Repository Profiles

Repository: `chipsalliance/chisel`

Template: `harness.repos.scala.chisel:template`

Workdir: `/workspace/chisel`

Choose the profile from build files at the checked-out base commit:

- `sbt-jdk8` (`hwe-chisel-sbt-jdk8:v1`) is for every selected revision that
  contains `build.sbt` and `project/build.properties`. It supplies JDK 8 and an
  SBT launcher that obeys the revision's pinned `sbt.version`. This includes the
  transition revisions that also contain `build.sc`, `mill`, or `build.mill`;
  use their still-supported SBT build.
- `mill-jdk21` (`hwe-chisel-mill-jdk21:v1`) is for revisions that contain
  `build.mill` after `build.sbt` was removed. It supplies JDK 21 and uses the
  checked-in `./mill` wrapper, which selects the revision's Mill 0.12 or Mill
  1.x version.

Do not choose from the pull-request date. Inspect `build.sbt`, `build.mill`,
`project/build.properties`, `.mill-version`, and the version directive at the
top of `build.mill`. Eighteen selected bases came from historical non-default
branches; both repository images already retain those exact commits under
`refs/hwe/base/`.

Both profiles contain Git, GCC/G++, Make, CMake, Ninja, Autotools, Python 3,
Icarus Verilog, Verilator, LLVM, Clang, and `FileCheck`. Java, SBT, Mill, and
Coursier traffic derives JVM proxy properties from Docker-provided proxy variables
during prepared-image construction; no proxy endpoint is retained in the image.

## Complete Case Preparation

A case-owned `prepare_script` replaces the profile default completely. It must
therefore load the selected build, fetch dependencies, and compile the test
scope needed by both persisted scripts.

For `sbt-jdk8`, begin with the revision-pinned launcher and use SBT commands
accepted by old 0.13 as well as new 1.x revisions. Typical preparation is:

```bash
test -f build.sbt
test -f project/build.properties
sbt "test:compile"
```

Use a narrower project-qualified compile when the changed code belongs to a
separate subproject. Do not replace the pinned SBT version or Scala version.

Some transition revisions intentionally expose a `disableFatalWarnings` JVM
property because their unchanged test tree no longer compiles with deprecation
warnings promoted to errors. Only when the checked-out `build.sbt` explicitly
checks that property, enable it before every preparation-time SBT invocation:

```bash
if grep -Fq 'sys.props.contains("disableFatalWarnings")' build.sbt; then
  export SBT_OPTS="${SBT_OPTS:-} -DdisableFatalWarnings=true"
fi
sbt "test:compile"
```

This switch only changes the repository's warning policy. Do not use it to
hide ordinary compilation errors, warnings introduced by the case source, or a
revision that does not define the property.

Some early revisions reference mutable FIRRTL snapshot coordinates that are no
longer published. When a compatible dated archive has been verified, select it
in the case-owned `prepare_script` with an `/usr/local/bin/sbt` wrapper that
passes `-DfirrtlVersion=...` before `/opt/sbt/sbt-launch.jar`. Keep the wrapper
in the prepared image so all four fresh validation containers use that version.
Do not edit `build.sbt`, change the profile default, or download only the FIRRTL
JAR; SBT must still resolve its transitive dependencies.

For `mill-jdk21`, use the checked-in wrapper and discover the current module
names before compiling:

```bash
test -f build.mill
test -x mill
./mill --version
./mill -i resolve __.test
```

Mill 0.12 and Mill 1.x Chisel trees do not expose identical module paths. Read
the resolver output and build file at the selected revision, then compile only
the test module used by the scripts. Do not install a system Mill or bypass the
wrapper.

When `gold.patch` changes `build.mill`, `release.mill`, or another loaded Mill
build-definition file, the prepared image must not retain Mill's generated
meta-build cache. After the preparation-time compile and before the prepared
snapshot is created, remove only that generated cache if it exists:

```bash
if [[ -d out/mill-build ]]; then
  rm -r -- out/mill-build
fi
```

Keep ordinary compiled module outputs. Each fresh base or gold container can
then load the appropriate unpatched or patched build definition itself.

If a case downloads a CIRCT release and its `.sha256` asset contains only a
bare digest, do not pass that file directly to `sha256sum -c`, which requires a
filename. Compare the first field with the archive digest explicitly:

```bash
expected_sha="$(awk 'NF {print $1; exit}' "$checksum_file")"
actual_sha="$(sha256sum "$archive" | awk '{print $1}')"
test "$actual_sha" = "$expected_sha"
```

The preparation script may install a case-specific package or generate files
required by the selected test path. Keep those operations out of `test.sh` and
`regression.sh`.

## Focused Verification

Prefer one narrow ScalaTest suite or one small elaboration/simulation program.
Useful routes include:

- a self-contained ScalaTest source created by the script under the revision's
  existing test-source tree, followed by SBT `testOnly` or the matching Mill
  `test.testOnly` target;
- CHIRRTL, FIRRTL, or SystemVerilog emission whose dynamic output demonstrates
  the repaired width, connection, naming, intrinsic, or lowering behavior;
- a small `BasicTester` or ChiselSim circuit for runtime semantics;
- a focused existing suite when the same suite exists and exercises the same
  behavior on both the base and gold states.

The persisted scripts must create any temporary Scala source, HDL, stimulus, or
configuration they need. A file added only by `gold.patch` cannot be the sole
test entrypoint. Use different class and file names from files added by the PR
to avoid a duplicate definition after the patch is applied.

Old revisions use ScalaTest 2 and repository helpers such as `ChiselFlatSpec`
and `assertTesterPasses`; later revisions use ScalaTest 3 and may use
`AnyFlatSpec`, `ChiselSim`, and `FileCheck`. Copy the import and suite style from
an existing test at the selected base instead of assuming the current API.

When the target behavior is observable during elaboration on an old revision,
prefer `Driver.emit` to `BasicTester` simulator execution. A modern Verilator
may reject C++ generated by an old Chisel release before the target behavior is
checked; that simulator failure is an environment error.

Use command exit status as the result signal and emit a distinct marker for the
intended base failure and gold success. Compilation failure is an intended
fail-to-pass signal only when the repair adds or changes the exact API exercised
by the focused test. Unrelated dependency, compiler, simulator, or build errors
are environment errors.

`regression.sh` must run a related behavior that passes on both source states.
Do not reuse the target assertion, run an entire repository suite, or treat a
source search, diff, import, version print, skipped test, or empty test selection
as verification. Check test-run output when an old runner can return zero after
running no tests.

When source changes affect generated compiler plugins, native simulator code,
or cached classes, force the narrow module to recompile in each script so the
fresh base and gold containers execute their current source state. Avoid broad
clean commands; fresh containers already isolate the four stages.

## Prepared Case Resources

Render a case-owned prepared image and use the local executor. It applies
`gold.patch` itself and runs the same `test.sh` and `regression.sh` bytes in four
fresh containers with host networking, 8 CPUs, 64 GiB memory, and
`/workspace/chisel` as the workdir. Apply the status and acceptance definitions
from the case-validation contract without redefining them here.
