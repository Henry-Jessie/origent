# LiteEth Case-Configuration Addendum

This addendum applies only to enjoy-digital/liteeth. The common Case prompt and
skills/repo-template/references/case-validation-contract.md remain
authoritative, including the status definitions, artifact ownership, result schema,
and acceptance policy.

## Profiles

The template workdir is /workspace/liteeth.

Use legacy-litex2022-py39 and repository image
hwe-liteeth-legacy-litex2022-py39:v1 when the selected base uses the legacy
Migen/SoC APIs. In the admitted candidates this is the 2020-2022 epoch through the
base of PR 120: LiteEth classes do not yet derive from LiteXModule, historical
tests import litex.soc.interconnect.stream_sim, and the generator can call legacy
helpers such as add_wb_master.

Use modern-litex2026-py39 and repository image
hwe-liteeth-modern-litex2026-py39:v1 when the selected base uses
LiteXModule and the newer LiteX bus APIs. In the admitted candidates this begins
with the base of PR 127 and continues through PR 197. The profile pins the 2026.04
LiteX/LiteICLink revisions because every selected base still contains
stream_sim compatibility imports; that compatibility layer disappeared upstream
after the selected history.

Inspect the checked-out base rather than choosing only from its date. A practical
boundary probe is whether LiteEth/test classes derive from LiteXModule, together
with the generator's use of legacy versus current SoC bus registration methods.
Do not upgrade or replace the profile's Migen, LiteX, or LiteICLink installations
inside prepare_script.

## Build and Preparation

LiteEth is a setuptools Python HDL repository. Older trees have a dependency-less
setup.py; newer trees declare unbounded pyyaml, litex, and liteiclink requirements.
There are no selected lockfiles or submodules. The repository images provide
Python 3.9, Migen, the profile-specific LiteX/LiteICLink epoch, PyYAML, pytest,
GCC/G++, Icarus Verilog, Verilator, Yosys, Make, and standard Unix tools.
Proprietary FPGA tools such as Vivado are not installed.

A usual complete case-owned preparation is:

    #!/usr/bin/env bash
    set -euo pipefail

    python -m pip install --no-deps -e .
    python -c "import liteeth, litex, migen"

Add only commit-specific generated-code or dependency work actually required by
the case. Keep checkout, patch application, test selection, retries, and verdicts
out of prepare_script. Do not run a broad suite during preparation: historical
full model suites can cross unrelated Etherbone API changes even when the target
environment is sound.

## Dynamic Verification Routes

Prefer the smallest route that exposes the changed hardware behavior:

- For standalone-generator changes, create the YAML configuration in a temporary
  directory inside the test script, run
  python liteeth/gen.py CONFIG --output-dir TEMP_BUILD, and inspect the generated
  gateware or elaboration output. Generated Verilog is valid dynamic evidence;
  repository source-text inspection is not.
- For packet, stream, MAC, CRC, UDP/IP, or PHY logic, create a temporary Python
  testbench and run a bounded Migen/LiteX simulation with
  litex.gen.sim.run_simulation. Drive ready/valid/last handshakes explicitly and
  assert packet data, length, termination, error, or recovery behavior.
- Existing focused unittest entry points can support regressions, for example
  individual methods in test.test_model, test.test_stream, test.test_packet,
  test.test_mac_wishbone, or the relevant protocol test. Select a method present
  at the base commit; do not assume the newest test layout.
- Icarus, Verilator, and Yosys are available when a focused emitted-HDL compile,
  simulation, or synthesis check materially strengthens the signal.

Make every loop and handshake wait bounded. Some historical stream tests wait
forever when the buggy FSM truncates a packet; a host timeout is then only a
timeout, not the intended fail. Add an in-test cycle budget and emit a precise
behavioral marker such as a missing last, truncated word count, wrong generated
port, or bad payload before exiting nonzero.

test.sh and regression.sh must each create and clean up their own temporary
stimulus/configuration/testbench. They must not rely on files added by the golden
patch. Use the same exact script bytes in base and gold containers, and keep the
regression meaningful but distinct from the target assertion.

## Historical Traps

- Do not run litex_setup.py or install unpinned current LiteX: it can remove
  stream_sim or legacy SoC helpers required by selected bases.
- Do not use setup.py test as a universal entry point. The repository later moved
  CI to pytest, while focused unittest invocations work across selected layouts.
- Generator configurations can name vendor toolchains while still performing
  useful Python elaboration with gateware compilation disabled. Do not require an
  unavailable proprietary tool when generated Verilog is sufficient.
- A generator process error caused by an unrelated dependency/API mismatch is
  error, not the intended base fail. Use the correct profile and require a
  target-specific signature.
- Parsing a generated Verilog module, simulator log, trace, or test report is
  allowed. Grepping LiteEth source code, the patch, Git state, or task metadata to
  decide PASS/FAIL is forbidden.

## Required Validation

The local executor owns the prepared image, baseline restoration, golden patch,
and four fresh validation containers:

| Stage | Patch state | Script | Expected |
|---|---|---|---|
| base_test | base | test.sh | intended behavioral fail |
| base_regression | base | regression.sh | pass |
| gold_test | base plus gold | test.sh | pass |
| gold_regression | base plus gold | regression.sh | pass |

Use a case-owned prepared image, local Docker with host networking, the template
workdir, and 8 CPU / 64Gi for every fresh container. Copy results and logs from
the local executor into the complete contract-shaped result.json. A generated
case is not accepted until mechanical acceptance and independent local-Docker
reverification both pass.
