# LiteX Repository Addendum

Apply this addendum together with `common_case_config_prompt.md` and the
authoritative Case Validation Contract. It is repository-specific guidance,
not a replacement for the contract's artifact ownership, result schema,
status definitions, script restrictions, or acceptance rules.

## Repository Profile

- Repository: `enjoy-digital/litex`
- Template: `harness.repos.python.litex:template`
- Profile: `py310-hdl`
- Repository-level image: `hwe-litex-py310-hdl:v1`
- Workdir: `/workspace/litex`
- Base runtime: Python 3.10 on Debian Bookworm

Use `py310-hdl` for every admitted candidate. The selected history spans 2017
through 2026, but the observed packaging transitions do not require separate
toolchain images: Python 3.10 supports the repository's Python 3.3+, 3.6+, and
3.7+ declarations, and commit-specific dependency or submodule setup belongs
in `prepare_script`.

The profile includes Git and a full repository history; Migen 0.9.2, pytest,
setuptools, wheel, pyserial, requests, packaging, and Meson; GCC/G++, Make,
CMake, Ninja, Bison, and Flex; Icarus Verilog, Verilator, and GHDL; device-tree
tools; and `riscv64-unknown-elf-gcc`. A case must still provide a complete
preparation script relative to this durable base.

## Build and Test Layout

LiteX combines several verification styles:

- Python packaging uses `setup.py` throughout the selected history and adds
  `pyproject.toml` in the recent tree.
- Migen-based simulations and unit tests live in `test/` (singular). Most can
  be run as focused `unittest` or pytest nodes without an external HDL
  simulator.
- Gateware generation and complete SoC simulation may invoke Verilator,
  Icarus, Make, and native C/C++ compilation under `litex/build/sim/`.
- BIOS and support libraries under `litex/soc/software/` use Make/Meson and
  may require a CPU-specific bare-metal compiler.
- `litex_setup.py` manages a much larger ecosystem of optional external cores.
  Do not initialize or install that ecosystem for a focused case unless the
  selected behavior genuinely requires it.

Prefer the smallest real dynamic verification route that exercises the
changed behavior. Useful command shapes include:

```bash
python -m unittest -v test.test_csr.TestCSR.test_csr_storage
python -m unittest -v test.test_wishbone.TestWishbone.test_sram_burst
python -m pytest -q test/test_axi.py -k '<focused-node-expression>'
```

Inspect the selected base tree before choosing module paths and class names.
Interconnect modules, CPU wrappers, and test names have moved over time; for
example, AXI code changes from a monolithic module to a package in newer
trees. Do not assume a recent import path works at an old base commit.

## Commit-Owned Preparation

Keep all commit-specific work in `prepare_script`. For the common Python/Migen
route, a suitable complete preparation normally installs explicit durable
dependencies and then the checked-out tree in editable mode:

```bash
python -m pip install 'migen==0.9.2' pyserial requests packaging
python -m pip install --no-build-isolation -e .
```

Adjust only when inspection of the selected base demonstrates a different
requirement. In particular:

- Pre-April-2020 `setup.py` files do not declare the runtime dependencies.
- The 2020 packaging epoch declares Migen and Python-data packages, while the
  March-2022 epoch moves Migen provisioning out of `setup.py`; installing
  Migen explicitly is therefore the safe cross-epoch default.
- Commits before the February-2020 submodule removal can contain `.gitmodules`.
  Initialize only the exact submodule path needed by the chosen dynamic test.
  Several historical URLs are obsolete, so avoid unrelated recursive setup.
- Do not use `litex_setup.py --init` or clone optional LiteX ecosystem
  repositories merely because they are listed. Add only dependencies required
  by the focused test.
- The profile supplies the RISC-V bare-metal compiler, but not every historical
  LM32, OpenRISC, PowerPC, or vendor FPGA toolchain. If the repaired behavior
  genuinely requires a missing durable toolchain, record
  `repo_template_needs_update` with evidence rather than disguising the failure.

The preparation script must not apply or inspect `gold.patch`, switch/reset the
checkout, run pass/fail selection, or place test execution in the prepared
image build. It must leave imports, generated prerequisites, and any required
build configuration ready for both persisted scripts.

## Test Design Guidance

Both scripts must be self-contained Bash programs with the contract-required
shebang and strict mode. Create temporary Python test modules, simulation
stimulus, generated headers, build directories, and other auxiliary files
inside the script, and remove them with a trap. Persist only `test.sh` and
`regression.sh`.

For Python/RTL changes, favor a short self-checking Migen simulation that
instantiates the affected LiteX component, drives its public bus or stream
interface, and asserts output data, handshakes, ordering, reset values, or
protocol responses. For generator/backend changes, run actual elaboration or
artifact generation and parse its generated output. For firmware changes, use
a real compilation or executable harness with proportionate stubs only when it
can exercise the public behavior without physical hardware.

Do not make absence of an upstream test file or a Python import error the final
target signal when a behavioral simulation can be constructed. Dependency,
collection, compilation, or elaboration failures are errors unless they are
the precise repaired interface behavior. Parseable markers should identify
the exact target assertion and its expected base/gold signatures.

Choose a small related regression that exercises a different invariant of the
same subsystem. A neighboring CSR reset test, Wishbone/AXI transaction test,
stream handshake test, or generator smoke can be appropriate. Do not rerun the
target under another name, and do not broaden to the entire repository once a
focused pair establishes the contract matrix.

## Case Execution and Results

Render a case-owned prepared image from `hwe-litex-py310-hdl:v1` using the
complete `prepare_script`, the supplied base commit, and the supplied case
image/context paths. Let the local executor own checkout, patch application,
baseline restoration, and the four fresh containers. Every prepared and test
container uses host networking, `/workspace/litex`, 8 CPUs, and 64 GiB.

The required observations remain base target fail, base regression pass, gold
target pass, and gold regression pass. Refer directly to
`skills/repo-template/references/case-validation-contract.md` for
the exact result fields, allowed enums, failure stages, status meanings, and
acceptance policy. Generation alone is not acceptance; the result must also
survive independent local-Docker reverify.
