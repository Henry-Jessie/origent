# FreeRTOS/FreeRTOS-Kernel Case Addendum

Use this addendum with `common_case_config_prompt.md` and the authoritative case
validation contract. Configure exactly the supplied case.

## Profile and image

Select the sole profile for every candidate:

```text
profile: host-cross-gcc11
repository image: hwe-freertos-kernel-host-cross-gcc11:v1
workdir: /workspace/freertos-kernel
```

The selected history contains 140 candidates (138 unique base commits) from
2020-02-23 through 2026-04-16. They share one durable environment: Ubuntu 22.04,
GCC/G++, Clang, Make, CMake/Ninja, Python, Ruby/CMock support packages, native
POSIX tools, Arm GNU Embedded, RISC-V GNU Embedded, QEMU Arm/RISC-V, GDB,
Valgrind, and tracing/coverage utilities. There is no checked-in compiler or
dependency lock that requires a second profile.

Historical layout differences are case preparation concerns, not profile
boundaries. The oldest `master` base has neither the POSIX port nor top-level
CMake. The POSIX port appears in March 2020. Top-level CMake appears on relevant
branches from 2021 onward and requires an application-supplied
`FreeRTOSConfig.h` plus a port selection. Optional partner/community port
submodules are not initialized because the selected candidates modify files
owned by the kernel repository, not those gitlinks.

## Choosing a dynamic verification route

Prefer the smallest route that executes the repaired behavior:

- For `tasks.c`, `queue.c`, `list.c`, `timers.c`, `event_groups.c`,
  `stream_buffer.c`, co-routines, and `portable/MemMang`, generate a focused C
  driver plus the minimal `FreeRTOSConfig.h`, port header, and API mocks. Compile
  the real repository source and execute the driver. Keep mocks limited to
  dependencies surrounding the behavior under test.
- For bases containing `portable/ThirdParty/GCC/Posix`, a focused native
  scheduler program can compile the POSIX port, its `utils/wait_for_event.c`,
  the required kernel sources, and one heap implementation with `gcc -pthread`.
  Use this only when real scheduling is important; an isolated executable
  harness is usually faster and more deterministic.
- For a base with top-level CMake, a generated configuration can use
  `-DFREERTOS_CONFIG_FILE_DIRECTORY=<dir>` and
  `-DFREERTOS_PORT=GCC_POSIX`. Do not assume CMake exists on early or non-main
  branch bases, and do not use a broad library build when a focused compile
  gives the required behavioral signal.
- For portable C code, compile an executable host harness with hardware access
  mocked at the documented port boundary. For architecture-dependent assembly
  or ABI behavior, use the installed Arm/RISC-V cross compiler and QEMU where
  the behavior can actually execute. A successful compile or source scan alone
  is not the repaired behavioral signal.
- The Ubuntu RISC-V cross compiler is GCC 10.2. Test candidate-specific ISA/ABI
  flags in the prepared image before relying on them. In particular, this
  compiler rejects explicit `_zicsr` subset suffix spelling; use an equivalent
  historical base ISA string when appropriate. An unsupported `-march` failure
  is a case construction error, never the expected target failure.
- Sanitizers, Valgrind, or a controlled assertion callback are useful for
  overflow, allocation, bounds, and double-free cases. Require a precise
  runtime outcome and reject unrelated crashes or compiler failures.

The upstream CMock workflow lives in the separate `FreeRTOS/FreeRTOS` aggregate
repository and checks out its own dependency graph. It is not present in this
kernel-only image. Do not make the full external suite the default and do not
fetch a moving `main` tree as a substitute for a focused case harness.

## Preparation and script ownership

The case-owned `prepare_script` runs after the exact base commit is checked out.
Use it only for complete commit-specific dependency/configuration preparation.
It must not apply the gold patch, change commits, decide pass/fail, or place test
logic in the repository template. Most focused cases need only tool/tree checks;
generated test inputs normally belong inside each test script.

Both `test.sh` and `regression.sh` must start with the required strict Bash
prologue and be self-contained. Each should create a private temporary directory
with cleanup, write its own config, mocks, driver, and build files there, compile
actual sources from `/workspace/freertos-kernel`, run the resulting program, and
use its exit status plus an exact runtime marker. Do not persist auxiliary test
files in the repository. Avoid warning text and gold-specific implementation
details unless the public behavior makes them normative.

`test.sh` must fail on the base state only after observing the intended target
signature and pass after `gold.patch`. `regression.sh` must exercise a separate,
meaningful nearby invariant and pass on both states. Do not duplicate the target
assertion, use a no-op, inspect repository source/diffs to decide the result, or
hide build and infrastructure errors as an expected failure.

## Validation

Invoke the supplied local executor once. It owns the prepared case image,
baseline restoration, gold patch application, and four fresh containers using
host networking, `8 CPU`, `64Gi`, and `/workspace/freertos-kernel`:

```text
base_test        base + test.sh        expected fail with target signature
base_regression  base + regression.sh  expected pass
gold_test        gold + test.sh        expected pass with target signature
gold_regression  gold + regression.sh  expected pass
```

Read every executor log and copy its evidence into the complete `result.json`.
Use the status definitions and failure-stage enums from
`case-validation-contract.md` without weakening them. `success` is valid only
when the executor reports mechanical acceptance for all four fresh-container
stages.

The executor may materialize `<artifact_dir>/prepared_head.txt` while capturing
the prepared snapshot.  Its value is already recorded in
`logs/local_execution.json`; after inspecting that evidence, remove only this
case-owned transient file before writing `result.json` so the artifact directory
contains exactly the contract-allowed files.
