# CIRCT Case Guidance

Repository: `llvm/circt`  
Template: `harness.repos.cpp.circt:template`  
Workdir: `/workspace/circt`

## Profile

Use `gcc12-exact-llvm` for every selected CIRCT baseline. The profile image is
`hwe-circt-gcc12-exact-llvm:v1`.

CIRCT tracks LLVM/MLIR through the `llvm` gitlink. The profile does not substitute a
fixed LLVM installation. After checkout, `/usr/local/bin/hwe-circt-prepare` reads
the exact gitlink, fetches that LLVM revision, configures a unified Release build
with assertions, and builds the requested targets. Call it from the complete
case-owned `prepare_script`, for example:

```bash
/usr/local/bin/hwe-circt-prepare circt-opt FileCheck
```

Choose only the tools required by the case. Common targets include `circt-opt`,
`circt-translate`, `firtool`, and `FileCheck`. Do not run `git submodule update` or
replace the recorded LLVM revision. Use a `7,200` second prepared-image build timeout
when invoking `scripts/run_hwe_case_local.py`; exact LLVM/MLIR compilation may exceed
the common 1,800 second default on a cold cache.

## Focused Validation

Most selected changes use textual MLIR/FIRRTL/SystemVerilog tests. Prefer a small
self-contained input created under a temporary directory and execute the relevant
tool or pass directly. `build/bin/FileCheck` may validate dynamic tool output.
Repository tests may also be run through their `RUN:` command when it remains
focused.

Both `test.sh` and `regression.sh` must rebuild the affected target before executing
it, so the gold-patched source is compiled in the gold containers:

```bash
cmake --build build --target circt-opt -- -j8
```

The target test must observe the changed compiler behavior. A compile failure caused
by missing LLVM headers, an unavailable tool target, or an unrelated parser error is
not a valid base failure. Use an exact failure marker for the base behavior and an
exact pass marker for the corrected behavior. The regression should exercise a
related valid transformation, translation, parser path, or an existing focused test
and pass in both states.

Historical paths and dialect names change. Inspect the selected baseline before
writing the temporary input or command; do not assume a modern pass spelling works
on an older commit. Patches involving Python bindings, ESI runtime libraries, Slang,
Verilator integration, or other optional components may require additional build
targets or packages. Report `repo_template_needs_update` only when a valid case needs
a durable repository-level capability absent from this profile.

Follow the common Case contract for the four fresh-container stages, self-contained
scripts, status meanings, result schema, and `8 CPU / 64Gi` resources. Do not apply
patches or inspect source text from either persisted test script.
