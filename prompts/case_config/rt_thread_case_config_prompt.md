# RT-Thread Case Configuration Guidance

Use `harness.repos.c.rt_thread:template` and select one explicit profile.

## Profiles

| Profile | Repository image | Intended history |
|---|---|---|
| `legacy-py2-scons3-gcc11` | `hwe-rt-thread-legacy-py2-gcc11:v2` | Python 2 build scripts before the 2021 Python 3 migration |
| `modern-py3-scons4-gcc11` | `hwe-rt-thread-modern-py3-gcc11:v3` | Python 3 compatible build scripts |

Both use `/workspace/rt-thread`. Inspect the selected baseline's
`tools/building.py`, `bsp/simulator/SConstruct`, and `bsp/simulator/rtconfig.py`.
Use the legacy profile when those scripts contain Python 2-only syntax; otherwise
use the modern profile. Do not choose a profile from the PR number alone.

The legacy image provides Python 2.7.18, SCons 3.0.1, GCC 11 and multilib. Its
preparation enables RT-Thread's existing `RT_USING_NOLIBC` host-simulator option
when an old `rtconfig.h` lacks it. The modern image provides Python 3, SCons 4.8.1
and GCC 11. Both helpers normalize the host GCC path, old libc boundary, and a
missing single-core `RT_CPUS_NR` default. Both images include common host build
dependencies and open-source QEMU/cross tools, without a persisted proxy endpoint.
Both profiles now include ELF32 multilib and a conventional `cc` entry point.
The preparation helper removes Linux `winmm` links, supplies the historical
backtrace depth default, and normalizes old simulator libc headers to the host
ABI. These are shared epoch fixes and should not be reimplemented in Cases.

SDL 1.2, `RT_DEBUG_NOT_IN_INTERRUPT`, and `SOCKET_TABLE_STEP_LEN` have each
appeared only in one Case. Treat those as Case-specific preparation or exclusion
unless the same failure repeats; they do not block repository-wide generation.

## Complete Preparation

The case-owned `prepare_script` must be complete. The standard route is:

```bash
/usr/local/bin/hwe-rtthread-prepare
```

This applies the profile's Python-era compatibility, clears stale SCons metadata,
builds `bsp/simulator`, and verifies that a simulator executable was produced.
Add only commit-specific configuration required by the selected behavior. Do not
apply the gold patch during preparation.

If a test or regression depends on patched source included in the simulator, call
the following inside that fresh stage before running it:

```bash
/usr/local/bin/hwe-rtthread-rebuild
```

Gold-stage containers apply the patch after preparation, so a binary inherited from
the prepared image still contains base-state code until it is rebuilt.

## Dynamic Verification Routes

Prefer hardware-independent behavior. Useful routes include:

- compile and execute one affected kernel, libc, utility, or driver algorithm with
  a small case-owned C harness and the minimum required RT-Thread API shim;
- build and run a focused RT-Thread utest through `bsp/simulator` or an open-source
  QEMU BSP when the selected baseline already supports it;
- exercise SCons configuration or generated artifacts only when the repaired
  behavior is itself a build-system behavior;
- parse runtime output, return codes, generated files, or simulator traces produced
  by the dynamic command.

Do not substitute source greps, patch inspection, `git diff`, or expected source
text for execution. A compiler error counts as the target failure only when the PR
repairs that exact compile-time contract and the diagnostic is specific. Missing
board hardware, unavailable proprietary IDEs, or an unrelated cross-toolchain error
is not a successful base failure.

Board-specific candidates may use a case-owned open-source cross build or QEMU route.
Do not require physical boards, flashing, vendor IDEs, or proprietary probes. When a
high-confidence PR still cannot produce a hardware-independent signal, use the case
contract's evidence-based status rather than inventing a host approximation.

## Script Rules

`prepare_script`, `test.sh`, and `regression.sh` must begin with:

```bash
#!/usr/bin/env bash
set -euo pipefail
```

Create temporary inputs and harnesses with `mktemp -d` and clean them with a trap.
Keep the target focused on one repaired behavior. The regression should cover a
small, directly related invariant on both base and gold. Avoid full BSP matrices or
broad unrelated utest suites when one focused dynamic route is sufficient.

Every test and regression invocation must finish within 1,200 seconds. Prepared
images and all four fresh-stage containers use host networking, 8 CPUs and 64 GiB.

## Required Matrix and Statuses

| Stage | Expected result |
|---|---|
| `base_test` | fail with the intended target signature |
| `base_regression` | pass |
| `gold_test` | pass with the intended target signature |
| `gold_regression` | pass |

Follow `skills/repo-template/references/case-validation-contract.md`
for artifact ownership, forbidden operations, complete result fields, status
definitions, mechanical acceptance and independent reverify. Persist a complete
`prepare_script`, `test.sh`, `regression.sh`, and `result.json`.
