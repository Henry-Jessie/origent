# HWE-Bench SFT Project Context

## Contents

- Workspace
- Selected Input and Clones
- Active Source Files
- Task-local Codex Home
- Network and Build Services

## Workspace

Run commands from the OriGent repository root (`<project-root>`). Scripts default `--project-root` to the parent directory of `scripts/`.

## Selected Input and Clones

Candidate selection manifests and PR rows live under:

```text
inputs/selections/
```

The default candidate JSONL and manifest paths are:

```text
inputs/selections/candidates.jsonl
inputs/selections/selected_repositories.csv
```

See `examples/candidate_input.example.jsonl` and `examples/selected_repositories.example.csv` for the expected schemas. Repository clones use normalized owner/repository paths:

```text
repo/<owner>__<repo>
```

Clone repositories with full history and Git LFS payload download disabled (`GIT_LFS_SKIP_SMUDGE=1`). Submodules are not initialized globally; verify selected base commits and initialize submodules only where a repository profile requires them.

## Active Source Files

The active common implementation is:

```text
harness/repos/common.py
scripts/render_repo_template.py
scripts/run_hwe_repo_profiles_codex.py
```

The admitted HWE reference-template pool is:

```text
harness/repos/vhdl/neorv32.py
harness/repos/cpp/yosys.py
harness/repos/cpp/verilator.py
harness/repos/python/cocotb.py
harness/repos/scala/chisel.py
harness/repos/cpp/circt.py
harness/repos/c/nuttx.py
harness/repos/rust/embassy.py
harness/repos/cpp/xls.py
```

Their main reusable coverage is:

```text
neorv32.py   VHDL, GHDL, RISC-V GCC, historical Makefile layouts
yosys.py     C++/Verilog, Make, GCC, Icarus/Verilator/Z3 verification
verilator.py C++/SystemVerilog, Autotools, GCC, historical Bison support
cocotb.py    Python/HDL, Make/setuptools epochs, open-source simulators
chisel.py    Scala/JVM, sbt and Mill, JDK epochs
circt.py     C++/MLIR, CMake/Ninja, exact LLVM gitlink builds
nuttx.py     C/RTOS, Kconfig/Make/CMake, cross compilers and QEMU
embassy.py   embedded Rust, rustup history, ARM GCC
xls.py       C++/DSLX, Bazel/WORKSPACE/Bzlmod history
```

Inspect the target repository's candidate languages, top-level build files,
toolchain pins, simulators, and dependency epochs before choosing references. Select
the smallest useful subset from this pool. Read only the selected files, record
their paths and selection rationale, and do not copy repository-specific Case
behavior into another repository. Selecting no reference is valid when none of the
nine materially matches the target.

Expected HWE files are:

```text
harness/repos/<language>/<repo_slug>.py
prompts/case_config/common_case_config_prompt.md
prompts/case_config/<repo_slug>_case_config_prompt.md
scripts/s09_run_hwe_case_config_codex.py
scripts/run_hwe_case_local.py
scripts/filter_hwe_case_acceptance.py
scripts/reverify_hwe_case_local.py
```

The Case generation and reverify scripts resolve repository assets by convention:
the template must be the unique `harness/repos/*/<repo_slug>.py` match and the
repository prompt must be
`prompts/case_config/<repo_slug>_case_config_prompt.md`. Only repositories that
satisfy the Stage B readiness and admission requirements in
`repo-template-workflow.md` are selected for full Case generation.

## Task-local Codex Home

The unified Profile prompt supplies `codex_home`. The outer runner sets `CODEX_HOME`
to that exact Home. Use the same value for every Stage B
`scripts/s09_run_hwe_case_config_codex.py` invocation by passing
`--codex-home <codex_home>`.

Do not substitute a default Home, copy authentication state, run `codex login` or
`codex logout`, or start an interactive login flow. Ensure the `codex` binary, API
credentials, and any required host proxy settings are already present in the shell
environment before invoking the outer runner. The installed skill under the supplied
`CODEX_HOME` should match the repository copy under `skills/repo-template/`. Do not
print credentials or secret environment values.

## Network and Build Services

If your host requires an HTTP(S) proxy, configure Docker builds and containers via
`~/.docker/config.json` (which injects `HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY`, and
their lowercase forms). Do not hardcode a proxy endpoint or port into a repository
template or prompt.

The Case runner preserves existing proxy bypass variables. If both forms are absent,
it supplies a local and cluster-service bypass list for the Codex worker process.

JVM build tools do not consistently use the generic HTTP proxy variables. A JVM
profile may derive temporary Java proxy properties from the Docker-provided
variables while constructing a prepared image. Do not persist the derived
`JAVA_TOOL_OPTIONS` in the base image.

Render profile contexts under the repository task's `profile_run_root`, then build
the profile image with the server's rootless Docker daemon:

```bash
docker build --network host --tag <image-name> <context-dir>
```

Verify the image in fresh local containers. Preserve the template workdir and the
same host-network execution contract used by Case validation:

```bash
docker run --rm --network host --cpus 8 --memory 64g \
  --workdir <template-workdir> <image-name> \
  bash -lc '<probe command>'
```

`scripts/run_hwe_case_local.py` owns fresh-container baseline restoration, patch
application, and the four required Stage B validation stages.
