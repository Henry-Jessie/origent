# Cheshire Case-Configuration Addendum

This addendum applies only to `pulp-platform/cheshire`. Follow the common Case
prompt and the authoritative validation contract at
`skills/repo-template/references/case-validation-contract.md`,
especially its **Result and Status Enums** and **Acceptance** sections.

## Repository profile

Use the existing profile explicitly:

```text
profile: bender027-rv64gcc13-vlt5
repository image: hwe-cheshire-bender027-rv64gcc13-vlt5:v1
workdir: /workspace/cheshire
```

This one profile covers the selected May 2023 through August 2025 history. All
21 inspected base commits retain Bender locks, Make-based generation, the
`riscv64-unknown-elf` software prefix, and SystemVerilog sources. Cheshire's CI
pins Bender 0.27.1 throughout that range. Later commits add Make targets and the
`sw/deps/cva6-sdk` submodule, but those are commit- or test-specific layout
changes rather than incompatible toolchain epochs.

The image provides:

- Bender 0.27.1;
- GCC/G++ 13, `riscv64-unknown-elf-gcc` 13.2, binutils, and a compatible LTO
  plugin layout;
- Verilator 5.020 and Icarus Verilog 12;
- Python 3.12 in `/opt/cheshire-venv`, with Cheshire's historical build and
  documentation packages;
- Make/CMake/Ninja, device-tree compiler, `sgdisk`, and common build utilities.

## Preparation policy

Keep `prepare_script` complete but proportional to the selected behavior.
Pure host-C unit tests of a repository C file/header and focused linker-script
tests normally need no Bender checkout or submodule initialization. Do not add
network work that the two scripts do not use.

When generated RTL or Bender dependencies are required, use the smallest
relevant preparation sequence. Typical commands are:

```bash
bender checkout
make -j1 hw-all
make -j1 sim-all
```

Use `-j1` for Cheshire's generated hardware and simulation assets. Historical
Make graphs can launch the same OpenTitan PLIC generator twice under parallel
Make and race on its staging directory. Compilation inside a focused test may
still use up to eight jobs when that build system is safe.

Initialize submodules only when the selected route consumes them:

```bash
git submodule sync -- sw/deps/printf
git submodule update --init --recursive sw/deps/printf
```

The `printf` submodule is required by many firmware/boot-ROM Make targets. The
`cva6-sdk` submodule exists only in later history and is needed for full Linux
images, not ordinary focused RTL or firmware-unit tests. Initialize it only when
the selected dynamic test truly requires those images. The repository template
keeps Git metadata available until the case-owned preparation finishes, so
submodule initialization belongs in `prepare_script` when needed.

Do not run unqualified `make all`: its forwarding behavior changes across the
history, and recent Makefiles deliberately leave the literal `all` target
empty. Use explicit targets such as `hw-all`, `sim-all`, `bootrom-all`, or a
specific software artifact.

Older bases keep Python dependencies in `.github/requirements.txt`; later ones
use root `requirements.txt`. The image already supplies the common union. If a
case needs an extra commit-specific Python package, install it in the existing
virtual environment during `prepare_script`.

## Focused dynamic verification patterns

Prefer the narrowest dynamic route that observes the repaired behavior.

### Firmware C and header behavior

For a localized boot-ROM, HAL, or inline-header behavior, compile the actual
repository C file or include the actual repository header in a temporary host
harness. Stub only hardware/MMIO dependencies, capture calls or register writes,
execute the harness, and assert observable values. Both `test.sh` and
`regression.sh` must create every stub header and harness source in a temporary
directory at runtime.

Useful forms include:

```bash
probe_dir=$(mktemp -d)
gcc -std=gnu11 -I"$probe_dir/include" -Dmain=cheshire_bootrom_entry \
  -c hw/bootrom/cheshire_bootrom.c -o "$probe_dir/bootrom.o"
gcc -std=gnu11 -fgnu89-inline -I"$probe_dir/include" -Isw/include \
  "$probe_dir/harness.c" -o "$probe_dir/probe"
"$probe_dir/probe"
```

Use `-fgnu89-inline` only for historical Cheshire headers whose non-static
`inline` definitions otherwise follow C99 external-inline semantics. The
dynamic program output and exit status must decide the result; do not inspect C
source text to decide PASS or FAIL.

### Linker and bare-metal layout behavior

For linker-script changes, generate a small RISC-V assembly or C object with
deliberate section sizes/alignments, link it through the actual repository
script, then use `riscv64-unknown-elf-nm`, `readelf`, or `objdump` on the
generated ELF. Assertions over generated symbols and sections are dynamic link
results and are appropriate signals.

Run scripts from `sw/link` when a linker script uses relative includes, for
example:

```bash
riscv64-unknown-elf-as -march=rv64gc "$probe_dir/probe.S" -o "$probe_dir/probe.o"
(
  cd sw/link
  riscv64-unknown-elf-ld -T spm.ld "$probe_dir/probe.o" -o "$probe_dir/probe.elf"
)
riscv64-unknown-elf-nm -n "$probe_dir/probe.elf"
```

### RTL and simulation behavior

Run `bender checkout` and serialized generation before an RTL test that needs
the dependency graph. Cheshire's Bender target flags vary slightly around the
late-2024 Make refactor. Inspect the checked-out `cheshire.mk`; typical flags
are `-t sim -t test -t cva6 -t cv64a6_imafdcsclic_sv39 -t rtl`, while newer
Makefiles expose them through `CHS_BENDER_RTL_FLAGS`.

A source list can be generated with:

```bash
bender script verilator -t sim -t test -t cva6 \
  -t cv64a6_imafdcsclic_sv39 -t rtl > "$probe_dir/cheshire-verilator.f"
```

Use that list only when it contains the focused design and the open simulator
can execute the intended behavior. Cheshire's repository simulation flow is
primarily Questa/VCS-oriented. Historical dependency testbench classes and
parameterized verification objects are not accepted by the profile's
Verilator, and the generated `target/sim/vsim/compile.cheshire_soc.tcl` is an
entry point, not proof of executable open-source simulation. A lint-only or
compile-only result is not a behavioral fail-to-pass signal.

When full proprietary simulation would be required, choose a smaller valid
dynamic boundary (for example a synthesizable module, firmware function, or
generated ELF) only if it still observes the repaired behavior. Otherwise
record the correct contract status; never convert a simulator/tool error into
the expected base failure.

## Test and regression scripts

Both persisted scripts must start with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

Each script must create its testbench, C harness, stubs, stimulus, and temporary
outputs internally. Do not persist auxiliary test files. `test.sh` must observe
one behavior changed by the gold patch and emit an exact base-failure or
gold-pass marker. `regression.sh` must execute a distinct but closely related
invariant and pass on both states; it cannot be a no-op, a second copy of the
target assertion, or a source-text check.

Good regression boundaries include a neighboring frequency regime, unaffected
register programming in the same HAL operation, or an unaffected section and
entry point produced by the same link. Prefer parseable markers between
`HWE_BENCH_RESULTS_START` and `HWE_BENCH_RESULTS_END`.

Do not use source scans, `git diff`, `git status`, task metadata, or the patch as
the verdict. Compilation failures, missing dependencies, patch-application
failures, and unsupported simulator constructs are errors, not the intended
base `fail` result.

## Required local execution

Select `bender027-rv64gcc13-vlt5`, supply the complete case-owned
`prepare_script`, and let `scripts/run_hwe_case_local.py` render a unique
case-owned prepared image. Do not reuse the repository image name for a case.

The executor must run these four stages from the same prepared image in four
fresh local Docker containers:

| Stage | State | Required outcome |
|---|---|---|
| `base_test` | base | intended behavioral fail |
| `base_regression` | base | pass |
| `gold_test` | gold patch applied | pass |
| `gold_regression` | gold patch applied | pass |

Every container must use host networking, `/workspace/cheshire`, 8 CPUs, and
64 GiB memory. Copy all fields and log paths from the executor output into the
contract-shaped `result.json`. Use `success` only when the executor reports the
required matrix as accepted. For any other outcome, use the status and failure
definitions from the authoritative Case validation contract without weakening
them.
