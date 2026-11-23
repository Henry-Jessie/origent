# lowRISC/sonata-system Case Configuration Guidance

## Repository profile

Use the explicit `nix-flake-verilator` profile for every selected commit.
The repository contains `flake.nix` and `flake.lock` across the admitted candidate
window (2024-02 through 2025-09). Each lockfile pins that commit's `nixpkgs` and
`lowrisc-nix` toolchain, including FuseSoC, Verilator, CMake, Python, and the
CHERIoT and legacy RISC-V compilers. A separate chronological image profile is
therefore not justified. The repository-level image is
`hwe-sonata-system-nix224:v5`, its workdir is `/workspace/sonata-system`, and Nix
2.24 has flakes enabled.

The base image contains the full Git history but does not initialize submodules;
the repository vendors its HDL dependencies and selected history does not declare
`.gitmodules`. Do not add a submodule step unless the exact base commit proves it
is necessary.

## Commit-owned preparation

Always provide one complete `prepare_script`. Start from the already checked-out
base commit. Do not check out, reset, or apply the gold patch in preparation.
The renderer has already snapshotted that checkout into a new synthetic Git
repository before `prepare_script` starts, so `git rev-parse HEAD` is a generated
baseline commit and will not equal the candidate's original `base_sha`. Do not
reject preparation by comparing those hashes; use the commit-owned files and the
executor's metadata as the checkout authority.
The repository image already supplies FuseSoC, Verilator, GCC, CMake, Python,
and PyYAML. Prefer those image tools for focused builds and generators.
Historical `nix develop .#default` closures are large and some early commits
fail Nix's Python fixup, so enter a commit-local dev shell only when the chosen
route genuinely needs a dependency unavailable in the image; never realize the
full default shell merely for version or graph checks. When Nix is needed, use
the commit-local flake without rewriting its lockfile:

```bash
env -u PYTHONPATH nix develop --accept-flake-config --no-write-lock-file .#default \
  --command bash -lc '<build or preparation commands>'
```

Prefer realizing only the needed route. Useful repository entry points include:

- Full simulator: `nix build --accept-flake-config --no-write-lock-file
  .#sonata-simulator`, or inside the dev shell `fusesoc --cores-root=. run
  --target=sim --setup --build lowrisc:sonata:system --verilator_options="-j 8"
  --make_options="-j 8"`.
- RTL lint/elaboration on commits that expose it: `nix build
  --accept-flake-config --no-write-lock-file .#sonata-simulator-lint`, or use the
  `lint` FuseSoC target.
- CHERIoT firmware: use `sw/cheri/CMakeLists.txt` and
  `sw/cheri/cheriot_toolchain.cmake` from the selected commit inside its dev
  shell. Older commits have fewer software targets and sometimes no
  `nix/tests.nix`; inspect the exact tree before choosing a target.
- Legacy firmware: use `sw/legacy/CMakeLists.txt` when present. The flake dev
  shell provides the historical RISC-V compiler.
- Focused DPI behavior: compile a small temporary C++ harness against the
  relevant sources under `dv/dpi/` with the image compiler when sufficient.
  Exercise the model's
  public pin/DPI behavior; do not decide pass/fail by reading source text.
- Focused RTL behavior: create the temporary SystemVerilog testbench inside the
  persisted script, then invoke Verilator (or another flake-provided simulator)
  against the minimal dependency set. Full-system simulation is appropriate only
  when the repaired behavior cannot be isolated credibly.

Nix commands may use the repository's declared lowRISC binary cache via
`--accept-flake-config`. Unset the image's host-tool `PYTHONPATH` for `nix develop`
or `nix build` so it cannot leak Python 3.12 packages into an older commit's pinned
Python. Do not hard-code proxy endpoints. Nix shell activation is
process-local: either build all persistent executables/artifacts during
`prepare_script`, or invoke `nix develop ... --command` again from `test.sh` and
`regression.sh`. Keep generated build products inside the repository so the
prepared baseline snapshot records them.

## Historical traps

- The image's host FuseSoC 2.2.1 is useful for core discovery, and its Python
  generator imports are present, but historical lowRISC `primgen.py` expects a
  different GAPI structure. A broad host-FuseSoC setup can fail with
  `Key 'cores' not found in GAPI structure`; use the commit-pinned Nix route for
  a full generated graph, or avoid that graph for a credible focused case.
- Early 2024 uses an older simulator top/executable name and a much smaller flake;
  later commits use `top_verilator` and add `tests-simulator`, lint, codegen, and
  software outputs. Discover names from the selected base commit.
- `sonata.core` is the full-system FuseSoC entry point;
  `sonata_system.core` is primarily the design fileset. Both files and their
  target parameters change over time.
- Many RTL changes also require generated/vendor packages. Avoid compiling a
  broad hand-picked RTL list when FuseSoC can resolve the graph.
- The simulated firmware flow can be expensive. Reuse a preparation-built
  simulator or firmware binary in both scripts, but run every validation stage in
  its fresh container. Do not rebuild equivalent broad targets in each script.
- FPGA/Vivado-only behavior, timing constraints, physical board peripherals, and
  real USB/JTAG interactions are not reliable local-Docker signals. Seek an
  observable Verilator, DPI, firmware, or focused RTL model; classify genuinely
  hardware-only candidates according to the Case contract.
- Some PRs add functionality without a pre-existing self-checking route. Do not
  weaken the behavioral matrix into lint-only or source inspection merely to make
  such a case pass.

## Test and result requirements

`test.sh` and `regression.sh` must each be self-contained, start with
`#!/usr/bin/env bash` and `set -euo pipefail`, internally create temporary
stimulus/testbench files, and run real dynamic compilation, simulation, or
software verification. The focused test must observe the repaired public behavior
and the regression must exercise a meaningful related invariant without
duplicating it. Do not persist auxiliary test sources beside the two scripts.

Use the supplied local executor and a case-owned prepared image. It owns checkout,
gold-patch application, prepared-baseline restoration, and all four fresh
containers. Preserve the requested host network, `8 CPU`, `64Gi`, and 1,200-second
per-script allowance. The required matrix is base test fail, base regression pass,
gold test pass, and gold regression pass.

Follow `references/case-validation-contract.md` from the installed
`repo-template` skill for the authoritative artifact schema, status
definitions (`success`, `task_quality_issue`, `uncreatable`, and
`repo_template_needs_update`), failure semantics, and mechanical acceptance. In
particular, unrelated compile or infrastructure failures are errors, not the
intended base failure.
