# efabless/openlane2 repository addendum

Use the profile that matches the checked-out dependency epoch. The repository
template exposes exactly these profiles:

| Profile | Image | History boundary |
| --- | --- | --- |
| `classic-openlane20-py311` | `hwe-openlane2-classic-openlane20-py311:v1` | setup.py + requirements.txt trees through the pre-Poetry era (for example PR13 and PR394); OpenLane 2.0.0 runtime, Yosys 0.38, KLayout 0.28.17, Magic 8.3.466, OpenROAD and Verilator 5.018 |
| `modern-openlane22-py311` | `hwe-openlane2-modern-openlane22-py311:v1` | pyproject.toml/Poetry trees from the 2.1+ transition onward (for example PR551, PR650 and PR673); OpenLane 2.2.0 runtime, Yosys 0.46, KLayout 0.29.4, Magic 8.3.489, OpenROAD and Verilator 5.018 |

Both images contain the full 472-commit Git history at `/workspace/openlane2`,
start in that workdir, and provide Python 3.11, pytest, tkinter, the OpenLane
EDA executables, and the repository's runtime Python paths. The classic image
checks out its source in a 2.2 checkout stage because the 2.0 image's Git/OpenSSL
cannot clone HTTPS. Do not initialize submodules globally; initialize one only
inside a case `prepare_script` if that specific commit and test demonstrably need
it.

## Preparation

`prepare_script` owns all commit-specific setup after the executor checks out
`base_sha`. Keep the required bash prologue. Verify the expected manifest for the
selected profile, then install the checked-out package editable with:

```bash
python -m pip install --no-deps --no-build-isolation --editable .
```

The `--no-deps` choice preserves the matching Nix EDA Python modules already in
the image. Both images include the small support set (`rapidfuzz`,
`yamlcore==0.0.2`, `semver>=3,<4`, and `ioplace-parser==0.4.0` with
`antlr4-python3-runtime==4.13.2`); do not let pip downgrade these to stale
runtime ranges declared by historical metadata. Install any additional small
case-only dependency in `prepare_script`, never in a test script. Run a focused
import or `python -m pytest --version` check before creating the prepared snapshot.

## Verification routes

OpenLane is a Python API/CLI orchestrating Tcl and durable EDA tools. Good focused
tests exercise one changed API/configuration function or invoke a small OpenROAD,
Yosys, KLayout, Magic, or Verilator flow with temporary inputs created inside the
script. Existing unit tests under `test/` are useful starting points, but keep
`test.sh` focused on the PR's repaired behavior and use `regression.sh` for a
different, related invariant. YAML-era configuration tests can use
`openlane.config.Config` and `yamlcore`; Tcl changes can use `TclUtils` with
`tkinter.Tcl`; OpenROAD floorplan changes should execute the Tcl arithmetic or a
minimal OpenROAD script and assert semantic coordinates rather than source text.

Historical traps include setup.py versus Poetry manifests, KLayout's 0.28/0.29
API boundary, stale ioplace-parser ANTLR requirements, and commits that add or
rename Tcl environment variables. A test must not assume a current-tree module or
configuration key exists at an older base commit. Avoid full PDK hardening flows:
they are slow and generally require external PDK data not present in these images.

## Script and result contract

Persist exactly `prepare_script`, `test.sh`, and `regression.sh`; each test creates
its own temporary fixture and uses exit status plus a meaningful dynamic marker.
The executor runs four fresh host-networked containers with 8 CPUs, 64 GiB, a
2,048-PID limit, and `/workspace/openlane2` as workdir:

* base + `test.sh` must fail with the intended target signature;
* base + `regression.sh` must pass;
* gold patch + `test.sh` must pass with the target-pass signature;
* gold patch + `regression.sh` must pass.

Do not read `gold.patch`, diffs, source text, or task metadata from either test
script, and do not reset or patch Git there. Keep tests self-contained, bounded by
the executor's 1,200-second stage timeout, and independent of exact incidental
warning formatting unless the public behavior requires it. Record all fields and
statuses exactly as specified in
`skills/repo-template/references/case-validation-contract.md`.
