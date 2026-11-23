# MicroZig Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract is authoritative for artifact ownership, script restrictions, the
four-container matrix, result fields, status meanings, and acceptance.

## Repository Profile

Repository: `ZigEmbeddedGroup/microzig`

Template: `harness.repos.zig.microzig:template`

Workdir: `/workspace/microzig`

Use the single `zig-toolchain-history` profile for every selected commit:

- repository image: `hwe-microzig-zig-toolchain-history:v1`
- base system: Debian Bookworm
- Zig releases: 0.9.1; pinned 2022 development compilers
  0.10.0-dev.2859+0101a5f75 and 0.10.0-dev.3685+dae7aeb33; the pinned
  April 2023 compiler 0.11.0-dev.2563+35f9c8444; and stable 0.10.1,
  0.11.0, 0.12.0, 0.13.0, 0.14.0, 0.14.1, and 0.15.1
- native tools: Git/Git LFS, GCC/G++, Make, CMake, Ninja, Python, SQLite,
  AVR GCC/binutils/libc, and ordinary archive/patch utilities
- global Zig cache seeds for the repository-pinned libxml2, SQLite, argument
  parser, Intel HEX, and zqlite revisions used by the selected 0.13-0.15
  history

The 143 selected rows contain 136 unique base commits from 2022-01-27 through
2026-03-28. All commits are present in the full-history image. The checkout
stage selects Zig from the checked-out CI version first, then
`minimum_zig_version`, with verified fallbacks for the pre-pin 0.9/0.10 history
and the short 0.13-to-0.14 `master` migration. `/usr/local/bin/zig` routes to
that selected release. Early 2022 uses Zig 0.9; the May-July and August-
December 2022 `master` epochs use separate pinned development builds; and
April 2023 pre-pin source uses a pinned Zig development build
that supports both its new multi-object `for`/build APIs and the legacy
`@enumToInt` builtin removed before stable Zig 0.11. Do not override
`HWE_ZIG_VERSION` unless inspection of
the exact commit proves that the repository selector is wrong; such a mismatch
is a `repo_template_needs_update` result.

Separate repository profiles are unnecessary: the incompatibilities are Zig
compiler-language epochs, and the releases coexist without conflicting system
packages. The selected history has no Git submodules. Do not initialize
submodules speculatively.

## Complete Case Preparation

A case-owned `prepare_script` replaces the profile default completely. It must
prepare the checked-out base commit for both persisted scripts:

1. Start with `zig version` and confirm it matches the checked-out workflow or
   manifest evidence.
2. Identify the narrow package, port, simulator, or tool containing the
   affected behavior. Resolve its Zig package dependencies during preparation.
3. Compile that package's tests or affected example far enough to populate the
   image cache and expose unavailable historical dependencies before the four
   validation containers run.
4. Keep any generated package metadata, fixtures, code, or dependency edits in
   the prepared snapshot. Do not generate them for the first time in
   `test.sh` or `regression.sh`.

Historical layouts include:

- 2022 through early 2023: root `src/` plus `tests/` or `test/`, generally with
  a root `zig build test` entry point;
- Zig 0.11: Generation 2 `core/`, `board-support/`, `examples/`, and `tools/`;
- Zig 0.12/0.13: `core/`, `bsp/`, `examples/`, `tools/`, and root aggregate
  build steps such as `run-bsp-tests`;
- Zig 0.14/0.15: `build-internals/`, `core/`, `drivers/`, `port/`, `sim/`,
  `tools/`, and package-local `zig build test` steps.

Prefer a package-local preparation command over a repository-wide release or
website build. Examples, subject to exact-commit inspection, include:

```bash
zig build test
(cd core && zig test src/core/usb.zig)
(cd drivers && zig build test)
(cd tools/regz && zig build test)
(cd tools/uf2 && zig build test)
(cd tools/esp-image && zig build test)
(cd sim/aviron && zig build test)
```

When a focused source imports a parent or sibling path, do not invoke that
leaf file as an isolated Zig module root. Use its package-local build step or
an exact-epoch `zig test` module-root option demonstrated by the compiler's
help output, so valid repository-relative imports remain inside the module.
Do not add an example/BSP matrix after a package-local host test already
compiles the affected path. If a necessary build graph demonstrably fans out
under repository concurrency, use that Zig epoch's supported small job cap
(for example `zig build -j2 ...`) instead of accepting `SystemResources` as a
task limitation.

For Zig 0.13 and newer, the repository router supplies `-j2` to `zig build`
when the command has no explicit `-j` option. This is the verified safe default
for three concurrent MicroZig Case workers under the 2,048-PID container limit.
Do not bypass it with an unbounded direct compiler path.

At the Zig 0.15.1 `tools/regz` epoch, a Debug executable compile can still be
terminated without a source diagnostic under shared-host pressure even with a
small job cap. When the case needs the `regz` executable, use
`zig build -j1 -Doptimize=ReleaseSafe` consistently in preparation and both
validation scripts. That exact package configuration has been verified in a
fresh 8-CPU/64-GiB/2,048-PID container; do not mix a ReleaseSafe preparation
with Debug validation commands.

These are patterns, not a fallback chain. Use only the command demonstrated by
the selected commit and affected code. A historical Zig 0.11 root graph can
fetch an obsolete archive and currently fail with `ConnectionRefused` or
`EndOfStream`; a host `zig test` on the affected source may remain fully usable.
Do not broaden preparation or add blind retries to conceal an unavailable
dependency. Classify the case from evidence when its target genuinely requires
that archive.

The profile seeds the exact repository-pinned dependency identities used by
the selected regz and Aviron epochs. Prefer the checked-in package graph as-is;
do not rewrite its URLs, hashes, or manifests in a case script. If a different
commit introduces a dependency identity absent from the global cache and the
remote is durably unavailable, report the observed identity as a repository
template gap.

## Dynamic Verification Guidance

Prefer host-executable Zig tests for pure MMIO helpers, USB/HID descriptors,
register parsing, build utilities, drivers with mock transports, PIO assembly,
and similar logic. Aviron provides a real host-side AVR instruction simulator;
its focused tests are stronger than source inspection and may use the installed
AVR GNU tools to create stimuli.

Both scripts must create any new Zig harness, mock device, input XML/ATDF/SVD,
assembly stimulus, or configuration under a fresh temporary directory and
remove it with a trap. They may invoke repository package commands, but no
auxiliary test source may remain after the script. Run the affected Zig command
inside each script so the gold container recompiles changed repository source;
do not rely only on a binary cached during preparation.

For a repaired compile-time API contract, a focused compile can be the target
signal if successful or rejected compilation is the behavior under test.
Distinguish the intended diagnostic category and semantic trigger from an
unrelated compiler or dependency error. Runtime defects need an executed
assertion or simulator observation. A cross-compiled firmware/example is useful
regression evidence, but it does not establish real peripheral behavior. Use a
host mock or pure helper where possible; otherwise record a quality limitation
instead of claiming hardware execution.

Historical PIO assembly and register-generation harnesses can legitimately
exceed Zig's default 1,000 backwards-branch comptime quota before reaching the
behavioral assertion. When the exact dynamic compile shows that signature, put
a proportional `@setEvalBranchQuota(...)` in the temporary harness's relevant
comptime scope; do not classify the unrelated default quota as the target fail.
If a script creates a temporary package manifest, mirror the checked-out Zig
epoch's manifest schema rather than current syntax. In particular, Zig 0.13
temporary `build.zig.zon` files need a top-level `.paths = .{"."}` (or the
equivalent exact file list) so all four stages reach the behavioral assertion.

Avoid full release packaging, website generation, flashing scripts, physical
serial/USB probes, and hardware-in-the-loop paths. Several root build steps are
aggregators and may fetch unrelated ports or tools. Use a narrow package-local
test or example build. `regression.sh` should exercise one meaningful related
invariant, host unit group, simulator case, or firmware compile that passes in
both states; it must not duplicate the target stimulus or merely report the Zig
version.

## Result Matrix and Resources

Use the local executor with a case-owned prepared image. It supplies four fresh
containers with host networking, 8 CPUs, 64 GiB memory, a 2,048-process limit,
and `/workspace/microzig` as the workdir.

| Stage | Required outcome |
|---|---|
| `base_test` | intended target failure |
| `base_regression` | pass |
| `gold_test` | pass |
| `gold_regression` | pass |

Apply the status definitions and acceptance policy in
`case-validation-contract.md` directly. Generation-only success is not
acceptance; independent reverify must rebuild the recorded preparation and pass
the same four-stage matrix.
