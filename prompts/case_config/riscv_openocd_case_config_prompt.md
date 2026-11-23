# riscv-collab/riscv-openocd Case Guidance

Use the repository template at
`harness.repos.c.riscv_openocd:template`. The only available profile is
`gcc11-autotools`; select it explicitly for every case.

## Repository environment

- Repository-level image: `hwe-riscv-openocd-gcc11-autotools:v1`
- Workdir: `/workspace/riscv-openocd`
- Base OS/toolchain: Ubuntu 22.04, GCC/G++ 11, Autoconf 2.71, Automake 1.16,
  Libtool, Make, Flex, Bison, pkg-config, Python 3, GDB, Valgrind, Sparse,
  RISC-V bare-metal GCC, and QEMU system emulation.
- Host libraries include libusb 0.1/1.0, libftdi, hidapi, Capstone, libgpiod,
  libjaylink, and JimTcl development files. The prepared checkout uses the
  repository's exact JimTcl gitlink as a regular vendored directory.
- The repository uses GNU Autotools throughout the admitted 2017-2025
  history. Old and middle revisions default to internal JimTcl; recent
  revisions default to system JimTcl. The template deliberately normalizes
  all epochs to the exact internal JimTcl gitlink, so do not fetch or update
  submodules in a case-owned preparation script.

The single profile is justified by successful old, middle, and recent builds
with GCC 11. Durable variation is confined to Autotools options, JimTcl
policy, and legacy compiler/link behavior; it does not require another base
toolchain.

## Complete case preparation

The case-owned `prepare_script` replaces the profile default setup, so it must
perform the complete post-checkout build preparation. A suitable starting
pattern is:

```bash
#!/usr/bin/env bash
set -euo pipefail

./bootstrap nosubmodule
configure_args=(
    --disable-werror
    --enable-internal-jimtcl
    --disable-internal-libjaylink
    --disable-jlink
)
if ./configure --help | grep -q -- '--enable-dummy'; then
    configure_args+=(--enable-dummy)
    export CFLAGS="${CFLAGS:-} -fcommon"
fi
./configure "${configure_args[@]}"
make -j8
test -x src/openocd
src/openocd --version
```

Adapt only when the selected commit or dynamic test needs an observed option.
Keep all checkout, dependency generation, and build setup in
`prepare_script`; do not move it into `test.sh` or `regression.sh`. The
template has already checked out `base_sha`, materialized JimTcl, removed the
upstream Git metadata, and created the source-baseline snapshot before the
case-owned script runs.

Historical traps:

- Do not run plain `./bootstrap` on old commits: it follows obsolete
  `repo.or.cz` submodule URLs. Use `./bootstrap nosubmodule`; JimTcl is already
  present.
- On old commits, modern system libjaylink can be detected even when internal
  libjaylink is disabled. Also pass `--disable-jlink`; the admitted cases are
  RISC-V target/server changes rather than J-Link driver changes.
- GCC 10 and later default to `-fno-common`. Old dummy-adapter sources need
  `-fcommon`, but only add it when `--enable-dummy` exists.
- Some recent commits accept `nosubmodule` as a compatibility spelling while
  making external JimTcl the default. Continue to pass
  `--enable-internal-jimtcl` for the materialized gitlink.
- `make check` is not a broad RISC-V behavioral suite. Recent upstream CI can
  use Spike plus riscv-tests, but Spike and that external checkout are not a
  repository-profile dependency. Prefer a focused host-only route unless the
  case truly requires the external simulator.
- The prepared binary reflects the base source. When `gold.patch` changes a
  source used by `src/openocd`, each self-contained validation script that
  executes the binary must run an incremental `make -j8` first so the fresh
  gold container does not execute stale base objects.

## Focused dynamic verification patterns

Choose the smallest route that observes the repaired behavior:

- For instruction encoders and header-level helpers, have the script create a
  temporary C harness under `mktemp -d`, include the repository header,
  compile it with `gcc -I.`, and execute it. Compare runtime values against
  independently calculated architectural encodings or invariants. Legal-field
  behavior is often a useful separate regression.
- For command registration, validation, and server configuration, execute
  `src/openocd` with `-c` commands and assert its exit status plus a precise
  runtime marker. Older revisions use `interface dummy` and `adapter_khz`;
  newer revisions use `adapter driver dummy` and `adapter speed`. A typical
  hardware-independent RISC-V command setup creates a dummy JTAG TAP and a
  RISC-V target before invoking the target-specific command.
- For pure helper or state-machine changes, a temporary C harness may provide
  explicit stubs and link only the relevant compiled unit. Exercise the
  actual repository implementation; do not reproduce the patched algorithm
  in the test and call that a behavioral check.
- For GDB packet, RTOS, register-cache, memory translation, DMI, or batch
  changes, use controlled callback/stub state or a small software-driven
  protocol harness when real hardware is unnecessary. Assert returned status,
  emitted packet/log data, state transitions, or generated transactions.
- RISC-V GCC and QEMU are available for focused target-program execution, but
  QEMU's ordinary GDB stub is not automatically an OpenOCD DMI/JTAG target.
  Do not claim hardware-protocol coverage from a tool-version check or an
  unrelated QEMU boot.

Both `test.sh` and `regression.sh` must be self-contained, begin with
`#!/usr/bin/env bash` and `set -euo pipefail`, create all temporary inputs
internally, and use execution status as the primary signal. They must not
inspect source text, Git diffs/status, the patch, or task metadata to decide
PASS/FAIL. `regression.sh` must exercise meaningful related behavior and must
not duplicate the target assertion. Emit exact, parseable markers when
practical.

## Required validation

Use the four fresh-container matrix required by
`skills/repo-template/references/case-validation-contract.md`:

| Stage | State | Script | Expected |
|---|---|---|---|
| `base_test` | base | `test.sh` | intended target failure |
| `base_regression` | base | `regression.sh` | pass |
| `gold_test` | base plus `gold.patch` | `test.sh` | pass |
| `gold_regression` | base plus `gold.patch` | `regression.sh` | pass |

Invoke `scripts/run_hwe_case_local.py` exactly once for the case. Use a
case-owned prepared image and build context. The executor owns baseline
restoration and patch application, and it must run every stage in a new local
Docker container with host networking, `8 CPU`, `64Gi` memory, and
`/workspace/riscv-openocd` as workdir.

The status definitions, result fields, failure stages, enum values, and
acceptance policy in
`skills/repo-template/references/case-validation-contract.md`
are authoritative. Use `success` only when the local executor reports the
complete required matrix. Classify unrelated build errors as errors, not as
the intended base failure.
