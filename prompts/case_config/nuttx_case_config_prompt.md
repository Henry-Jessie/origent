# Apache NuttX Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The common contract owns the artifact schema, persisted-script restrictions,
four-session matrix, status meanings, timeouts, and acceptance rules.

## Repository Profile

Repository: `apache/nuttx`

Template: `harness.repos.c.nuttx:template`

Workdir: `/workspace/nuttx`

Adjacent applications repository: `/workspace/apps`

Use the single `host-sim-gcc11` profile for all commits:

- image: `hwe-nuttx-host-sim-gcc11:v1`
- base: Ubuntu 22.04
- host GCC: 11.4
- host Clang: 14.0
- CMake: 3.22
- Python: 3.10
- workdir: `/workspace/nuttx`

The image also provides Make, Ninja, Autotools, kconfig-frontends,
`genromfs`, `xxd`, QEMU system emulators, GDB multiarch, GCC 10 Arm and
RISC-V bare-metal cross toolchains, `expect`, `strace`, and `valgrind`.
Use only the tools that the selected case needs.

One profile covers the candidate history. Make and `tools/configure.sh` remain
available across the repository epochs; the later CMake flow is additive and
does not require a second compiler or OS epoch.

## Source and `nuttx-apps` Pairing

NuttX applications are a separate repository, not a submodule. The template
checks out the latest `apache/nuttx-apps` commit whose commit timestamp is not
later than the selected NuttX base commit. It does this before the case-owned
`prepare_script` runs. Do not fetch, switch, reset, or clean either repository
from a persisted case script.

The evaluator Git snapshot covers `/workspace/nuttx`; `/workspace/apps` is an
adjacent prepared dependency. Test scripts may temporarily replace an existing
application source such as `examples/hello/hello_main.c` to compile a focused
probe, but the script itself must contain all probe source and must restore the
file with a trap. Do not persist a helper source file as a case artifact.

Historical pre-2021 Makefiles regenerate `.version` whenever `.git` exists.
The template derives the release version before snapshotting and recreates the
matching lightweight tag in the evaluator repository. Do not remove that tag
or replace the prepared Git repository.

## Complete Case Preparation

A case-owned `prepare_script` replaces the profile default preparation
completely. For the broad host-simulator route it must perform the full setup:

```bash
#!/usr/bin/env bash
set -euo pipefail

cd /workspace/nuttx
test -x tools/configure.sh
test -d /workspace/apps

./tools/configure.sh -l -a ../apps sim:nsh
sed -i \
  's/^CONFIG_NSH_CONSOLE_LOGIN=y/# CONFIG_NSH_CONSOLE_LOGIN is not set/' \
  .config
make -j8
test -x nuttx
```

The console-login edit is needed for older `sim:nsh` defconfigs and is harmless
when the symbol is already disabled or absent. Add narrow Kconfig settings only
when the target behavior requires them. Do not configure one board in
preparation and silently test a different board later.

The prepared image contains objects and a simulator linked from the base
source. The outer executor applies `gold.patch` after image creation. Therefore
both `test.sh` and `regression.sh` must run `make -j8` after creating any
temporary probe and before executing `./nuttx`; otherwise the gold state can
reuse the stale base object or executable. Use the identical script bytes for
base and gold.

For a CMake-specific change, inspect the checked-out CMake presets/options and
write a complete CMake preparation route. Do not assume that the modern CMake
layout exists in commits before its 2023 introduction. Make is the preferred
cross-epoch route when it exercises the same production code.

## Focused Dynamic Verification

Compilation alone is useful preparation but is not an acceptable `test.sh`.
Run the affected software dynamically in the NuttX simulator or, when the PR
is board/architecture specific, in the smallest applicable QEMU or existing
repository test route.

For simulator-visible libc, VFS, scheduler, or networking behavior, a useful
pattern is:

1. back up `/workspace/apps/examples/hello/hello_main.c` and register a trap;
2. create a focused `main()` there from content embedded in the script;
3. rebuild with `make -j8`;
4. start `./nuttx` with `expect`, wait for `nsh>`, run `hello`, and capture a
   unique complete marker line;
5. parse the marker and make the script exit status reflect the target or
   regression predicate.

`expect` is more reliable than an immediate stdin pipe for old simulator
snapshots, which may discard input during boot. Keep one simulator active per
script. The simulator can use host-global IPC resources, so do not run multiple
NuttX simulator instances concurrently in one case.

Stage A established these representative behavior routes:

- PR 1863 (`access`): a missing path returns `0` on the base and
  `-1`/`ENOENT` with gold; access to `/` remains `0` in both states.
- PR 8495 (`strtold`): malformed exponent input `1.0e+x` leaves `endptr`
  unusable on the base and stops at offset 4 (`+x`) with gold. A normal decimal
  parse is a related regression path.
- PR 16994 (`fclose`): closing the same stream twice triggers heap corruption
  on the base; gold returns `EOF` with `errno == EINVAL`. The first valid close
  succeeds in both states.

These are examples of verified repository mechanics, not permission to hardcode
case outcomes without executing current compiled source. Inspect the selected
issue and gold patch during generation, then design the smallest dynamic
observation for that PR.

When replacing the hello application, include `<nuttx/config.h>` and use the
historical-compatible entry point:

```c
int main(int argc, FAR char *argv[])
```

Do not read the target implementation, inspect `gold.patch`, query Git history,
or apply/reverse a patch from `test.sh` or `regression.sh`. Those scripts decide
pass/fail only from compilation and dynamic output. Exact marker matching is
preferred over broad greps for words such as `error` or `pass`.

## Regression Selection

`regression.sh` must exercise meaningful nearby behavior and pass on both base
and gold. Good pairings include:

- invalid-path behavior in `test.sh` and existing-path behavior in regression;
- malformed numeric input in `test.sh` and a normal numeric parse in
  regression;
- invalid or repeated stream closure in `test.sh` and one valid open/write/
  close cycle in regression;
- an edge condition in a queue or circular buffer and ordinary non-full
  read/write behavior in regression;
- a changed network error path and a local deterministic success path using
  the same API.

Do not duplicate `test.sh`, treat a build-only check as regression, or accept an
unrelated simulator startup marker as preservation evidence.

## Architecture- and Driver-Specific Cases

Do not claim a host simulator proves target-only assembly, interrupt controller,
MMU, bus, or peripheral behavior. Prefer an existing supported QEMU board and a
focused runtime application when possible. Use the supplied Arm or RISC-V cross
compiler matching that board's checked-out configuration.

If a valid selected case needs a durable compiler, emulator, host library, or
repository-level dependency absent from this image, return
`repo_template_needs_update` with the exact missing capability. If the behavior
requires unavailable physical hardware and cannot be reproduced faithfully in
the simulator, QEMU, or an existing software test, classify it according to the
common contract rather than manufacturing a compile-only success.

## Prepared Case Resources

Render every generated case with its case-owned prepared image. Use the local
executor so the same image supplies four fresh `8 CPU / 64 GiB` containers for
the required matrix. Keep preparation and each test stage within the common
contract's timeouts; prefer a focused incremental simulator rebuild over a full
repository `tools/testbuild.sh` sweep.
