# ROHD Case-Configuration Addendum

This addendum applies only to `intel/rohd`. Follow the common Case prompt and
`skills/repo-template/references/case-validation-contract.md` for
artifact ownership, the result schema, status and failure enums, and mechanical
acceptance. Do not weaken those definitions here.

## Profiles and workdir

Use `harness.repos.dart.rohd:template` with an explicit profile and work in
`/workspace/rohd`.

- `legacy-dart2` uses repository image `hwe-rohd-dart2:v1` and Dart 2.19.6.
  Select it when the checked-out root `pubspec.yaml` requires Dart below 3,
  including the transitional `>=2.19.0 <4.0.0` epoch unless the selected tree
  demonstrably requires Dart 3 syntax or behavior.
- `modern-dart3` uses repository image `hwe-rohd-dart3:v1` and Dart 3.10.7.
  Select it when the root SDK lower bound is Dart 3 or the selected tree uses
  Dart 3-only source.

The admitted history has 106 rows at 98 unique base commits, dated 2021-09-27
through 2026-04-17. Sixty rows require Dart below 3, thirteen admit both Dart
2 and 3 (`>=2.19 <4`), and thirty-three require Dart 3. Read the selected
base's actual SDK constraint; dates and PR numbers are not profile boundaries.
If the source syntax and declared SDK constraint conflict with both profiles,
record `repo_template_needs_update` with the observed evidence rather than
silently changing toolchains.

Both images include Git, GCC/G++, Make, Icarus Verilog and `vvp`, Node, and
common archive/build utilities. The Dart 2 and Dart 3 base images respectively
provide Icarus 11 and 12. The template keeps the complete upstream history for
checkout, then the prepared-image renderer replaces it with a local prepared
baseline snapshot.

## Complete preparation

The renderer checks out `base_sha` before running the case-owned
`prepare_script`. A normal complete preparation is:

```bash
#!/usr/bin/env bash
set -euo pipefail

test -f pubspec.yaml
test -d lib
test -d test
dart --version
iverilog -V
dart pub get
dart test --help >/dev/null
```

Add commit-specific generated-code or package setup only when the selected
tree proves it is required. Keep all dependency resolution and setup here;
neither persisted verification script may run `dart pub get`, change commits,
or apply a patch. ROHD itself has no submodules in the admitted history. Do not
prepare unrelated nested documentation or DevTools packages merely because
they exist in a recent checkout.

Historical API names and layouts vary. Early trees use `LogicValues`; later
trees consolidate on `LogicValue`. Check APIs at `base_sha` instead of copying
a modern reproduction into an old case. Root `dart test` is the primary
software entry point. Some newer CI also exercises the Node test platform, but
prefer VM tests unless the target is specifically JavaScript-platform behavior.

## Focused dynamic verification

Each `test.sh` and `regression.sh` must have the contract shebang and strict
mode, create any temporary Dart test or stimulus internally, and remove it
with a trap. A useful pattern is to create a uniquely named file under `test/`
and execute only that file with:

```bash
dart test "$probe_file" -r expanded
```

Useful focused routes include:

- value, arithmetic, comparison, simulator, collection, and public-API fixes:
  run a small `package:test` reproduction using the API available at the base;
- elaboration and module-graph fixes: construct and `await` a small module,
  exercise simulation or synthesis, and assert observable ports, values, or
  exceptions;
- synthesis and connectivity fixes: call `generateSynth()` and parse the
  generated SystemVerilog as dynamic output; when meaningful, compile or run it
  through `SimCompare.checkIverilogVector` so Icarus checks the emitted HDL;
- simulator fixes: drive a minimal stimulus through ROHD's `Simulator`, reset
  shared simulator state between tests, and assert values or events;
- JavaScript-only behavior: run the focused test with the repository-supported
  Node platform after confirming that platform exists at the selected base;
- performance fixes: reproduce the reported scale and operation, but use a
  threshold only when base/gold measurements show a wide, repeatable separation
  under the fixed 8-CPU container. A mere external timeout is not an intended
  behavioral assertion; classify a case with no stable performance oracle as a
  `task_quality_issue`.

Generated SystemVerilog, simulator traces, benchmark measurements, and runtime
diagnostics may be checked because they are products of a real execution. Do
not inspect repository source, Git state, the gold patch, or static diffs to
decide pass/fail. Avoid exact generated temporary symbol names and exact error
formatting unless the public contract makes them observable. A compile,
dependency, or simulator error unrelated to the target is `error`, never the
intended base `fail`.

`regression.sh` should cover a small, meaningful neighboring invariant: for
example ordinary-width arithmetic beside a wide-value fix, an unchanged
simulator operation beside an event fix, or a focused Icarus-backed net test
beside a synthesis-connectivity fix. It must not duplicate `test.sh` or expand
to the full suite once the required signal is established.

## Required local-Docker matrix

Render one case-owned prepared image with the complete case-owned preparation.
Use host networking, `/workspace/rohd`, 8 CPUs, and 64 GiB for every stage.
Run the same persisted script bytes in four fresh containers:

| Stage | Script | Required outcome |
|---|---|---|
| `base_test` | `test.sh` | intended target failure |
| `base_regression` | `regression.sh` | pass |
| `gold_test` | `test.sh` | pass |
| `gold_regression` | `regression.sh` | pass |

Emit target-specific, parseable markers where practical and record non-empty
base-failure and gold-pass signatures. Run the supplied local executor once,
inspect every log, and write a complete `result.json`. Generation alone is not
acceptance; the result must also pass independent local-Docker reverification.
