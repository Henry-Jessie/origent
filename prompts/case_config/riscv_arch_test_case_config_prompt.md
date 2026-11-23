# \`riscv-non-isa/riscv-arch-test\` case addendum

Use one of the two repository profiles supplied in \`Current Case\`. The
template import path is
\`harness.repos.assembly.riscv_arch_test:template\`, and both profiles use
\`/workspace/riscv-arch-test\` as their workdir.

## Profile selection

- Select \`legacy-py310\` (repository image
  \`hwe-riscv-arch-test-legacy:v1\`) when the selected base has no root
  \`pyproject.toml\`. This covers the classic Make-based architecture tests
  (2019 through mid-2024) and the later in-tree RISCOF/riscv-isac/riscv-ctg
  layout with a root \`requirements.txt\` (late 2024 through July 2025).
- Select \`act4-uv\` (repository image \`hwe-riscv-arch-test-act4:v1\`) when
  the selected base has the root uv workspace files \`pyproject.toml\` and
  \`uv.lock\`. The selected ACT4 bases begin in December 2025. Early ACT4
  commits require Python 3.12 and an \`external/riscv-unified-db\` gitlink;
  later selected commits use Python 3.14 plus the Ruby UDB gems.

Do not choose by PR number alone. Confirm the build metadata at \`base_sha\`.
The template conditionally materializes only the early ACT4
\`external/riscv-unified-db\` submodule before it removes the upstream Git
metadata. Documentation submodules are intentionally not initialized for Case
validation.

## Supplied environment

Both images contain Make and normal Unix build tools, uv 0.11.14, QEMU system
emulators, and xPack RISC-V GCC 15.2.0-1. The compiler is available under its
native \`riscv-none-elf-*\` prefix and through \`riscv32-unknown-elf-*\` and
\`riscv64-unknown-elf-*\` aliases.

The ACT4 image also contains:

- Spike built at \`56fd48e786604770fac73a8873c80525c1f00eed\`, the revision
  used at the end of the selected May 2026 history;
- \`sail_riscv_sim\` 0.11, matching the selected ACT4 Docker/config epoch;
- Ruby 3.4.9 and Bundler 4.0.12 for the later UDB Gemfile lock;
- uv-managed Python downloads, so each base's \`.python-version\` remains
  authoritative.

No commercial simulator, proprietary OVP package, or hardware service is
available. Prefer the open-source focused routes below.

## Commit-specific preparation

\`prepare_script.sh\` must perform all setup needed by both persisted tests.
The case-owned script replaces the profile default, so include the relevant
steps explicitly.

For classic Make bases, inspect \`Makefile\`, \`Makefile.include\`,
\`riscv-test-suite/<suite>/Makefile\`, \`riscv-test-env\`, and the selected
\`riscv-target\` layout. Set the historical \`RISCV_PREFIX\`, \`XLEN\`,
\`RISCV_TARGET\`, \`RISCV_DEVICE\`, and \`RISCV_ISA\` values only when the
focused flow requires them. A proportional compile or preprocess check is
usually more reliable than the repository's default OVP simulation.

For RISCOF/riscv-isac bases with \`requirements.txt\`, a typical preparation
start is:

\`\`\`bash
uv venv --python 3.10 .venv
uv pip install --python .venv/bin/python \
  -r requirements.txt riscof riscv-config==2.17.0
\`\`\`

The explicit \`riscv-config\` pin is required: the Python-3.10-compatible
RISCOF release imports the pre-3.x WARL API, which was removed from current
3.x packages.

When validating changes to the in-tree \`riscv-isac\` or \`riscv-ctg\`, point
\`PYTHONPATH\` at that checkout so execution uses the patched source rather
than only the similarly named PyPI package. Some historical setup scripts are
not themselves installable on modern setuptools, so a source-tree
\`PYTHONPATH\` plus installed runtime dependencies is preferred.

For ACT4 bases, begin with \`uv sync --frozen\`. Use \`uv run python\`,
\`uv run testgen\`, \`uv run covergroupgen\`, or the corresponding focused
Make target. Inspect the selected tree because the early workspace used
\`generators/tests/testgen\` and \`generators/ctp\`, while later bases use
\`generators/testgen\` and \`generators/coverage\`. If the focused \`act\`
route reaches the later Ruby-backed UDB, also run \`bundle install\` from
\`framework/src/act/data\` during preparation. Do not initialize the
documentation submodule.

## Focused dynamic verification

Prefer the smallest behaviorally complete route for the patch:

- For Python generator, parser, decoder, or coverage changes, run the in-tree
  module against temporary inputs and assert its public output or generated
  assembly. A Python assertion over executed generator output is valid; a
  decision based only on reading source text is not.
- For assembly macros, environment headers, linker scripts, and generated
  tests, have each persisted script create a temporary \`.S\` driver and
  compile or preprocess it with the correct \`-march\`, \`-mabi\`, and include
  directories. Inspect an object/ELF with binutils or execute a suitable ELF
  under Spike, QEMU, or Sail when runtime behavior is needed.
- For ACT4 test generation, direct output to a temporary directory where the
  CLI supports it. \`make tests EXTENSIONS=<small-suite>\` is useful during
  exploration, but do not turn a focused case into an unrelated full
  generation or coverage run.
- Passing ACT4 simulator summaries contain
  \`RVCP-SUMMARY: TEST PASSED - Test File\`; use a stable semantic marker of
  the focused run, not incidental diagnostics.

\`test.sh\` must create all temporary inputs internally and demonstrate the
repaired behavior: intended failure on the base and pass after
\`gold.patch\`. \`regression.sh\` must independently exercise a related
invariant and pass in both states. Neither script may inspect source text,
Git state, task metadata, or the patch to decide its result. Compilation or a
missing dependency is an error unless it is itself the specified observable
behavior.

## Validation contract

Follow
\`skills/repo-template/references/case-validation-contract.md\`
directly for artifact ownership, script restrictions, result fields and
enums, failure stages, and status definitions. The required fresh-container
matrix is:

| stage | state | expected |
| --- | --- | --- |
| \`base_test\` | base only | fail with the intended signature |
| \`base_regression\` | base only | pass |
| \`gold_test\` | base plus \`gold.patch\` | pass with the intended signature |
| \`gold_regression\` | base plus \`gold.patch\` | pass |

Use the supplied local executor exactly once. It owns the case image, patch
application, and four fresh Docker containers with host networking, 8 CPUs,
64 GiB, and the template workdir. A generation-only result is not acceptance.
