# FPGA-Research/FABulous case guidance

## Profiles and workdir

Use exactly one of the template's two profiles. Both use
`/workspace/fabulous` and include Git, Python, build essentials, Yosys,
Icarus Verilog, Verilator, GHDL, Z3, and Graphviz.

- `legacy-py311` (`hwe-fabulous-legacy-py311:v1`): select when the base tree
  has no root `pyproject.toml` Python requirement or declares Python 3.9.
  This covers the flat `fabric_generator`/`fabric_cad` histories and the early
  uppercase `FABulous` package through the August 2024 dependency epoch.
- `modern-py312` (`hwe-fabulous-modern-py312:v1`): select when the base
  `pyproject.toml` contains `requires-python = ">=3.12"`. It supports both the
  uppercase `FABulous` package and the lowercase `fabulous` package introduced
  in February 2026. It also includes `uv` and Nix; use the base commit's
  `uv.lock` and `flake.lock` when they exist.

Do not infer the profile from current-main paths. Inspect the supplied base
commit's root `pyproject.toml` with `git show`.

## Build and verification routes

FABulous is primarily a Python FPGA-fabric generator with emitted Verilog/VHDL
and several open-source simulation routes. Useful focused checks include:

- Run a small Python program that imports the changed generator/parser/model
  objects, constructs the smallest representative fabric or input, executes
  the changed API, and asserts properties of the returned object or generated
  artifact.
- Generate HDL or configuration into a temporary directory, then compile or
  simulate it with `iverilog`/`vvp`, `verilator`, or `ghdl`. Yosys can validate
  synthesis-facing Verilog and BLIF behavior.
- For commits containing repository tests, invoke only the narrow pytest node
  or a small related test selection. Historical trees often have no tests, so
  create temporary dynamic probes rather than treating source inspection as a
  test.
- Use the base commit's `FABulous.py`, package CLI, or generator module
  directly when editable installation is not meaningful. The flat 2021-2024
  trees typically need `numpy==1.23.5` and a compatible `fasm` 0.0.2 post
  release; avoid allowing an unconstrained NumPy upgrade to break deprecated
  aliases before testing the target behavior.
- Modern Python-only tests normally use `uv sync --group dev` followed by
  `uv run pytest ...`. Nix is reserved for a behavior that genuinely needs the
  pinned EDA/GDS environment: run the smallest relevant command through
  `nix develop --command ...`, not an unrelated full flow.

Keep `prepare_script` complete and commit-specific. Install Python dependencies,
initialize a required historical submodule, generate prerequisites, or enter
the commit-pinned tool environment there. Do not put setup or dependency
installation in `test.sh` or `regression.sh`. The historical `nextpnr-fabulous`
or `nextpnr` gitlink is optional for many generator cases; initialize it only
when the chosen dynamic behavior actually invokes that checkout.

## Historical traps

- Root layout changes are independent of the Python toolchain boundary: early
  trees are flat, middle trees use `FABulous`, and February 2026 onward uses
  `fabulous`. Match imports and paths to the selected base commit.
- Pre-May-2024 `pyproject.toml` can describe documentation rather than an
  installable FABulous package. Installing `requirements.txt` and executing
  from the repository root is often correct for these commits.
- Python 3.12 is a declared requirement after the August 2024 migration. Do
  not try to force those bases into the legacy profile.
- `uv.lock`, the Nix flake, the Taskfile, unified pytest runner, and lowercase
  test paths arrive at different times. Check their existence at `base_sha`
  rather than assuming current-main commands.
- GDS flows may require the commit-pinned Nix dependencies and PDK data. If the
  repaired behavior is isolated logic already exercised by a unit test, prefer
  that proportional route. Do not claim a target failure from an unrelated PDK,
  network, or OpenROAD setup error.
- Geometry and generated HDL/XML/text are valid observable outputs only when a
  Python execution actually produces or parses them. Do not decide PASS/FAIL
  by reading checked-in source or comparing the patch.

## Case contract

Create one case-owned prepared image using the selected profile and a complete
`prepare_script`. Create exactly two self-contained scripts: `test.sh` for the
repaired behavior and `regression.sh` for meaningful related behavior. Each
must generate any auxiliary files under a temporary directory and use a real
Python execution, compile, simulation, formal, or synthesis flow.

Use the local executor once. It must run the four required stages in separate
fresh containers with host networking, 8 CPUs, 64 GiB memory, and the template
workdir: base test fails with the intended signature; base regression passes;
gold test passes with the intended signature; gold regression passes. Follow
`skills/repo-template/references/case-validation-contract.md`
exactly for artifact ownership, forbidden script operations, result fields,
status definitions, and acceptance. A build/dependency failure is an error,
not the intended base failure.
