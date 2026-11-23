# SURF Case-Configuration Addendum

This addendum applies only to `slaclab/surf`. The common Case prompt and
`skills/repo-template/references/case-validation-contract.md` remain
authoritative for artifact ownership, script restrictions, result fields, status
definitions, and acceptance.

## Repository Profile

Select the explicit profile `ghdl6-cocotb2` for every SURF candidate.

- Repository-level image: `hwe-surf-ghdl6-cocotb2:v1`
- Workdir: `/workspace/surf`
- Sibling ruckus checkout: `/workspace/ruckus`
- Durable tools: GHDL 6.0.0 (mcode), Python 3.12, cocotb 2.0.1,
  cocotb-test 0.2.6, cocotbext-axi 0.1.26, pytest, Make, and Tcl

The candidate history spans legacy direct-GHDL Makefiles, later ruckus source
import, and recent pytest/cocotb regressions. Stage A demonstrated that the one
superset profile supports representative bases from 2017, 2023, and 2026, so
there is no incompatible toolchain boundary that warrants another profile.

## Build And Verification Layouts

SURF is a reusable VHDL/IP library, not a board application. Prefer an
open-source, focused GHDL route for the behavior touched by the case.

- Older trees commonly place packages under paths such as
  `base/general/rtl/StdRtlPkg.vhd`, `axi/rtl/AxiPkg.vhd`, and other flatter
  `*/rtl` layouts. Their top-level Makefile is a direct GHDL flow.
- Middle and newer trees use split paths such as `axi/axi-lite/rtl`,
  `axi/axi-stream/rtl`, and `axi/axi4/rtl`.
- Ruckus-era Makefiles import selected HDL into `build/SRC_VHDL/<library>`.
  The profile deliberately places ruckus beside SURF. Use
  `make MODULES=/workspace import` (or the equivalent inherited profile
  environment). Do not set `MODULES=$PWD`, which incorrectly resolves ruckus as
  `/workspace/surf/ruckus`.
- Pytest/cocotb tests first appeared under a flatter `tests/` layout and later
  moved into subsystem packages such as `tests/axi/axi4/`. Inspect the selected
  base before naming a test path or helper module.
- No inspected candidate epoch requires SURF submodule initialization.

The repository also contains vendor-specific and hardware-facing IP. Do not
choose Vivado, proprietary simulator, generated DCP/XCI, or physical-hardware
validation when a focused GHDL testbench can observe the repaired behavior. If
the behavior genuinely cannot be reproduced without unavailable proprietary
tools or hardware, classify the case under the contract instead of substituting
a static source check.

## Complete Case Preparation

The case-owned `prepare_script` must do all commit-specific setup after the
executor checks out `base_sha`. Keep it independent of `gold.patch` and suitable
for both base and gold containers.

- For a small package or RTL unit whose transitive sources are known, preparation
  may only need to verify the pinned tools and paths; `test.sh` and
  `regression.sh` can compile a minimal source set into a temporary work library.
- For a ruckus/cocotb route, run `make MODULES=/workspace import` in preparation
  so `build/SRC_VHDL/surf` and `build/SRC_VHDL/ruckus` become part of the
  prepared baseline image.
- Install additional Python dependencies only when the selected historical test
  imports them. The profile already supplies the standard cocotb stack.
- Avoid `pip install -e .` unless the case truly exercises the PyRogue package:
  historical `setup.py` derives a Git version and appends it to
  `python/surf/__init__.py`.
- Do not put checkout, dependency installation, ruckus import, or generated-code
  setup in either persisted test script.

## Focused Command Patterns

For disposable direct-GHDL tests, create every auxiliary VHDL file inside a
`mktemp -d` directory in the persisted script and remove it with a trap. A
typical compile flag set is:

```bash
--std=08 --ieee=synopsys -frelaxed-rules -fexplicit
```

Compile the dependency packages before the target and temporary testbench.
Sources which declare `library surf; use surf.StdRtlPkg.all;` must be analyzed
with `--work=surf`; pass the same explicit work name and workdir to analyze,
elaborate, and run. Legacy sources using `work.StdRtlPkg` also work when every
member of the focused set is consistently analyzed into that library.

For a repository pytest/cocotb test after ruckus import, use a single focused
node or parameter selection, for example:

```bash
python -m pytest -n 0 -q tests/<subsystem>/test_<unit>.py -k <case-id>
```

Do not rely on `xfail` as a target failure: use `--runxfail` or construct a
self-contained dynamic check so the repaired behavior actually exits nonzero on
base and zero on gold. Check the simulator log for the intended assertion,
payload, handshake, response, sideband, or timing result rather than treating
any compile error as the target signal.

`test.sh` and `regression.sh` must each be self-contained, start with the
required strict Bash preamble, and persist no auxiliary testbench. Keep
`regression.sh` meaningfully related but independent—for example, an unaffected
input range, width conversion, reset mode, or protocol path—not a duplicate or
no-op.

## Historical Traps

- VHDL source paths and test helper imports change across epochs; never assume
  the current checkout layout for an older base.
- GHDL arithmetic failures such as integer overflow or range assertions can be
  a credible target signal only when they arise from the exact repaired dynamic
  operation. Unrelated analysis/elaboration failures are errors.
- For integer-width, exponentiation, or range-boundary fixes, do not assume the
  immediately adjacent value is base-safe. Preflight the proposed regression
  vector and choose a comfortably in-range invariant that demonstrably passes
  on the unpatched base before consuming the single authoritative executor run.
- SURF packages frequently use Synopsys arithmetic libraries, so retain
  `--ieee=synopsys` and relaxed/explicit flags when compiling a focused legacy
  set.
- Ruckus import can include many files. Once a focused test demonstrates the
  required behavior, do not add broad unrelated regressions.
- AXI and stream fixes often depend on accepted handshakes, `RLAST`, response
  codes, IDs, byte lanes, `TKEEP`, or backpressure. Observe the relevant
  interface contract, not only final data when timing or sidebands are part of
  the patch.

## Required Validation Matrix And Runtime

The local executor owns patch application and must run the identical persisted
scripts through four fresh containers from the case-owned prepared image:

| Stage | Expected |
|---|---|
| `base_test` | intended target failure |
| `base_regression` | pass |
| `gold_test` | pass |
| `gold_regression` | pass |

Use the case-owned build context and image name. Every validation container must
use local Docker, host networking, workdir `/workspace/surf`, `8 CPU`, and
`64Gi` memory. Generation-only evidence is not acceptance; the mechanical
filter and independent local-Docker reverify must also pass.

Use the exact status meanings in the **Result and Status Enums** section of
`skills/repo-template/references/case-validation-contract.md`.
Do not weaken `success`, `task_quality_issue`, `uncreatable`, or
`repo_template_needs_update` based on this addendum.
