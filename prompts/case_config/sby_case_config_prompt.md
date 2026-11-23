# SBY Case-Configuration Addendum

This addendum applies only to `YosysHQ/sby`. Follow the common Case prompt and
`skills/repo-template/references/case-validation-contract.md` for
artifact ownership, required fields, script restrictions, result enums, status
definitions, the four-stage matrix, and acceptance. In particular, do not
weaken the contract meanings of `success`, `task_quality_issue`,
`uncreatable`, or `repo_template_needs_update`.

## Repository profiles

Repository: `YosysHQ/sby`

Template: `harness.repos.python.sby:template`

Workdir: `/workspace/sby`

Select exactly one existing profile from the checked-out base commit:

- `legacy-rtlil-alias`, image `hwe-sby-legacy-rtlil-alias:v1`: use when
  `176e59c3d8c9faf5ecde681f71a62e95abd4f3ec` is not an ancestor of the base.
  This image pins Yosys commit `d29499a10f0eaa1fc128de11b90e8fb9819c07f2`
  (0.46-era), which supports the deprecated `read_ilang` command and the later
  pre-transition SBY model-generation command surface.
- `modern-yosys062`, image `hwe-sby-modern-yosys062:v1`: use when that SBY
  transition commit is an ancestor of the base. It pins Yosys commit
  `ba8a0f5adf9a5f78826edbef7e3851429d185515` (Yosys 0.62).

The boundary is the 2024-11-05 SBY change from `(read_)ilang` to
`(read_)rtlil`, not the PR creation date. Confirm it with the supplied full
history, for example:

```bash
git merge-base --is-ancestor \
  176e59c3d8c9faf5ecde681f71a62e95abd4f3ec \
  <base-sha>
```

Do not use the modern image for an older base that emits `read_ilang`; Yosys
0.62 removed that command. Do not invent a case-local compatibility wrapper or
new profile.

Both images provide Python 3.11, Click, XMLSchema, GCC/G++, Make, native
Yosys/ABC/SMTBMC, Z3, Boolector, Icarus Verilog, Verilator, and SQLite. The
repository has no submodules in the selected history. Verific and commercial
CAD-suite components are not available.

## Complete case preparation

The case-owned `prepare_script` replaces profile-default preparation. Keep it
complete but narrow. Most cases need:

```bash
test -f Makefile
test -f sbysrc/sby.py
python3 -m compileall -q sbysrc
make install PREFIX=/usr/local YOSYS_RELEASE_VERSION='SBY HWE case'
sby --help >/dev/null
```

Older Makefiles ignore the explicit release-version variable. Do not check out
or reset commits, apply `gold.patch`, create tests, or decide results in the
preparation script. Install a commit-specific external engine there only when
the target genuinely requires it and its build is reproducible. The repository
images deliberately do not provide `btormc`, `btorsim`, `pono`, `avy`,
`suprove`, `rIC3`, `aigbmc`, `yices`, Verific, or `itp-bmc`.

## Dynamic verification routes

Prefer the smallest route that observes the repaired behavior:

- A self-contained `.sby` plus Verilog/SystemVerilog stimulus using
  `smtbmc z3` for BMC, cover, or prove behavior. Always name `z3` explicitly;
  historical SBY defaults may select an unavailable Yices executable.
- A self-contained `.sby` using `abc pdr` when the change is in the ABC engine
  or AIG/property handling.
- An executed Python driver with `PYTHONPATH=/workspace/sby/sbysrc` for parser,
  scheduler, status-database, engine-list, trace-summary, or command-line
  behavior. Assert observable return values, exceptions, database rows, or
  subprocess behavior; do not inspect source text.
- A focused historical repository test only when every required external
  engine is present. Prefer reproducing its narrow stimulus inside the test
  script over invoking the aggregate suite.

Both persisted scripts must create any `.sby`, HDL, Python driver, database,
or expected-output file under a `mktemp -d` directory and remove it with a
trap. Invoke the checked-out code through `/workspace/sby/sbysrc/sby.py` or the
installed `sby`. Do not depend on files added by `gold.patch`; the identical
script bytes must execute on the base state.

It is valid to check an exact SBY `DONE` status, engine status, traceback, or
runtime diagnostic when it is the intended behavior. An unrelated parser,
tool, dependency, or compilation error is `error`, not the required target
failure. A Python API probe must execute the repository implementation and
assert its behavior; it must not use `git diff`, `git status`, patch contents,
or static source matching.

Use a related but independent regression. Good regressions include a tiny
SMTBMC/Z3 property that passes, a neighboring parser or status-database API
invariant, or an ABC proof with an actual assertion. A version-only command,
no-op, duplicate target stimulus, or broad unrelated suite is not meaningful.

## Historical traps

- Selected bases before 2020 may not contain `tests/Makefile`; after 2022 the
  collected Make rules may skip tests whose external engines are absent. Do
  not equate a skipped test with dynamic evidence.
- The SBY/Yosys projects often land coordinated changes. Use the selected
  profile first; if a target also requires a newer unreleased Yosys feature,
  demonstrate that the sourced task is unreproducible before choosing a
  contract failure status.
- Yosys 0.46 preserves the deprecated `read_ilang` alias; Yosys 0.62 does not.
  Conversely, recent SBY bases use `read_rtlil` and belong on the modern image.
- VHDL tests in this repository may require proprietary Verific. Do not claim
  they ran on the open-source image. Prefer an equivalent open-source route
  only when it validates the same observable behavior.
- Boolector from Debian is available but old. Z3 is the preferred SMT solver
  for focused cases. ABC is built from the Yosys pin in each profile.
- SBY work directories are destructive by default. Always run target and
  regression jobs beneath script-owned temporary directories and use `-f`
  only there.

## Required validation

Render a case-owned prepared image from the selected repository image using the
complete case-owned `prepare_script`. The local executor must confirm metadata,
the case-owned image identity, `/workspace/sby`, host networking, `8 CPU`, and
`64Gi` for each of four fresh containers:

| Stage | Script | Required result |
|---|---|---|
| `base_test` | `test.sh` | fail with the intended target signature |
| `base_regression` | `regression.sh` | pass |
| `gold_test` | the same `test.sh` | pass with the target success signature |
| `gold_regression` | the same `regression.sh` | pass |

Generation alone is not acceptance. Inspect the executor result and every log,
write the complete contract-shaped `result.json`, pass mechanical acceptance,
and require independent local-Docker reverify.
