# PandA-bambu Case-Configuration Addendum

Use this addendum together with
`skills/repo-template/references/case-validation-contract.md`.
The contract owns artifact ownership, script restrictions, the four-container
matrix, result fields, status meanings, and acceptance.

## Repository Profiles

Repository: `ferrandi/PandA-bambu`

Template: `harness.repos.cpp.panda_bambu:template`

Workdir: `/workspace/panda-bambu`

The selected history crosses a durable configure and filesystem boundary:

- Use `gcc7-bionic-legacy` (`hwe-panda-bambu-gcc7-bionic-legacy:v1`) for
  selected bases through PR 192, dated 2023-07-24 or earlier. These sources
  retain a C++11 fallback and compiled Boost filesystem/system dependencies.
- Use `gcc8-bionic-modern` (`hwe-panda-bambu-gcc8-bionic-modern:v1`) for
  selected bases beginning with PR 203, dated 2023-08-03 or later. These
  sources require C++17 after the STL filesystem migration; GCC 7 fails their
  configure probe, while GCC 8 passes it.

Both profiles use the project's Bionic dependency image and provide GCC 4.9,
GCC 7, GCC 8, Clang 4, Clang 12, Clang 13, Clang 16, Icarus Verilog 10.1, and Verilator
4.028. The profile compiler is the host compiler used to build PandA; it does
not prevent a focused HLS case from selecting one of the configured
`I386_GCC49`, `I386_GCC8`, `I386_CLANG4`, `I386_CLANG12`, `I386_CLANG13`, or `I386_CLANG16`
frontends when that frontend exists at the checked-out epoch.

## Complete Case Preparation

A case-owned `prepare_script` replaces the profile default completely. It must
therefore initialize required source dependencies and build the checked-out
commit before either test runs. Use this shape, selecting the compiler pair
for the assigned profile:

```bash
if [[ -f .gitmodules ]]; then
  git submodule sync --recursive
  for submodule_path in ext/pugixml ext/abseil/abseil-cpp; do
    if git ls-files --stage "$submodule_path" | grep -q '^160000 '; then
      git submodule update --init --recursive "$submodule_path"
    fi
  done
fi
make -f Makefile.init
mkdir -p obj
cd obj
../configure --prefix=/opt/panda --enable-opt --enable-release --disable-flopoco \
  CC=gcc-8 CXX=g++-8 CXXFLAGS=\"-include map\"
make -j8
make install
test -x ./src/bambu
```

For `gcc7-bionic-legacy`, use `CC=gcc CXX=g++`; the base image's unversioned
pair is GCC 7. Do not initialize benchmark-only example submodules. The tracked
`ext/pugixml` and `ext/abseil/abseil-cpp` gitlinks are source dependencies in
the epochs where they occur. Inspect the checked-out gitlinks rather than
assuming both exist at every base.

Keep `CXXFLAGS=\"-include map\"` for all selected bases. Early 2023 headers use
`std::map` through a former transitive include; the forced standard header is
harmless for later sources and avoids a separate short-lived profile. The
template-owned checkout stage exports this flag before any case-owned
preparation runs, so do not remove it from a custom script.

The same wrapper pre-seeds the historical Boost Date_Time and Regex `exit`
link probes (`ac_cv_lib_boost_date_time___exit` and
`ac_cv_lib_boost_regex___exit`). Their vendored Autoconf macros conflict with
the forced include even though both libraries are installed; preserve these
variables in complete replacement preparations.

Keep `--disable-flopoco`: FloPoCo is not needed for the selected open-source
C/C++ HLS routes and is intentionally absent. Do not enable proprietary
ModelSim, XSIM, or vendor implementation flows merely because an historical
regression script mentions them.

Release mode is appropriate for ordinary synthesis and simulation, but it
defines `NDEBUG` and compiles out PandA's internal transformation-recording
hooks. If a candidate specifically tests transformation registration,
`--max-transformations`, or another debug-only internal analysis invariant,
use the same epoch profile and configure with `--disable-release` (retaining
`--enable-opt` and the selected host compiler). This is a build-mode choice,
not a third dependency profile.

## Rebuild After Patch Application

The prepared image contains `obj/src/bambu` built from the base source. The
executor applies `gold.patch` later in fresh containers. Both `test.sh` and
`regression.sh` must therefore perform the focused incremental rebuild needed
by the changed files before invoking Bambu, normally:

```bash
make -C obj -j8
make -C obj install
```

If the patch changes `configure.ac`, `Makefile.am`, generated configuration, or
gitlink content, rerun the corresponding Autotools/configure steps before that
build. Do not validate a source fix by invoking only the stale binary already
present in the prepared image.

## Dynamic Verification Guidance

Create all C/C++ stimulus, testbench data, XML, HDL, and expected-output inputs
inside `test.sh` or `regression.sh`, normally under a unique `/tmp` directory.
The identical script bytes must work in both base and gold containers, so do
not depend on a file introduced only by the patch.

Useful focused routes include:

- `/opt/panda/bin/bambu /tmp/input.c --compiler=I386_GCC49 --simulate
  --simulator=VERILATOR` for portable synthesis plus simulation;
- the same flow with a Clang frontend that the checked-out configure output
  reports as supported when the change concerns LLVM IR, opaque pointers, or
  Clang lowering;
- `--generate-interface=INFER` with a tiny generated testbench for AXI,
  interface inference, cache, and memory-controller behavior;
- a narrow existing regression-list entry through the checked-out
  `panda_regressions/hls` driver when it is portable and does not expand into
  an unrelated suite;
- a small compiled unit or executable route under `panda_unit` when the
  changed subsystem has a real dynamic unit entry point.

Use the frontend and simulator spellings accepted by the selected base; they
vary across history. Prefer Icarus or Verilator. A pure synthesis command can
be sufficient for a compiler crash, rejected input, invalid HDL generation, or
termination defect, but scheduling, interfaces, caches, testbench generation,
and arithmetic behavior normally require simulation or another executable
assertion. Parse Bambu/simulator reports and outputs rather than inspecting
source text to decide the result.

`regression.sh` must exercise related behavior that passes on both source
states. It cannot duplicate the target stimulus, run only `bambu --version`,
or invoke a repository-wide regression collection.

## Historical Traps

- Modern selected bases require C++17 and must use the GCC 8 host profile.
  Clang 16 is available as an HLS frontend, but it is not a viable modern host
  compiler in this Bionic image because its GCC 7 libstdc++ headers do not
  provide `<filesystem>`.
- Older selected bases can reference `I386_CLANG12` (for example PR 53), so
  use the profile-provided `clang-12` rather than downloading a frontend in a
  case script.
- `make -f Makefile.init` regenerates the Autotools files. Run it before the
  out-of-tree configure, and rerun it after an Autotools-input patch.
- The prepared executable is installed as `/opt/panda/bin/bambu`; use that
  full path. `obj/src/bambu` is the matching out-of-tree binary. Reinstall after
  patches that change installed data or libraries.
- Several checked-in regressions require proprietary simulators or FPGA
  tools. Do not reinterpret their absence as the target base failure. Build a
  focused Icarus/Verilator route when the behavior is observable there, or use
  the contract's evidence-backed status when it genuinely is not.
- Broad `panda_regressions` batches multiply compiler configurations and can
  take hours. Reproduce the narrow stimulus and relevant flags instead.
- The base image intentionally leaves submodules uninitialized; preparation
  initializes only source gitlinks required by the checked-out commit.
- Interface and simulation cases often require `--generate-tb` or
  `--simulate`; generating HDL without executing it is not enough when the
  expected behavior is runtime-visible.

## Prepared Case Resources

Render a case-owned prepared image and use the local executor. It supplies the
four required fresh containers with host networking, 8 CPUs, 64 GiB memory,
and `/workspace/panda-bambu` as the workdir. Apply the status definitions and
acceptance rules from the case-validation contract without redefining them.
