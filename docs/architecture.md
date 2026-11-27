# OriGent System Architecture

OriGent connects four stages into an end-to-end pipeline for training and evaluating repository-level hardware engineering agents:

```mermaid
flowchart LR
    A["GitHub Merged PRs<br/>(90 Hardware Repos)"] --> B["Stage 1: Environment Synthesis<br/>Profiles + Tests + 4-Stage Verify + PSGen"]
    B --> C["Harbor Tasks +<br/>Deduplicated OCI Images<br/>(18,257 pool tasks)"]
    C --> D["Stage 2: Teacher Rollouts & SFT<br/>(67 SFT Repos, OpenCode + Miles)"]
    C --> E["Stage 3: Online RL (GRPO)<br/>(23 Held-Out RL Repos, 2,163 Tasks)"]
    D --> E
    E --> F["Stage 4: Evaluation<br/>HWE-Bench v1.1 (6 Held-Out Repos, 417 Tasks)"]
```

## 1. Repository-Level Split (Zero Repository Leakage Across Stages)

To ensure that SFT, online RL, and evaluation measure generalization to unseen hardware repositories rather than memorizing repository internals, OriGent partitions repositories strictly:

| Split | Repositories | Synthesized Pool | Training / Eval Set | Purpose |
| --- | ---: | ---: | ---: | --- |
| **SFT** | 67 | 10,058 tasks | 8,444 trained tasks (9,664 segments; 8,447 trajectories & 8,861 Harbor tasks released) | Behavioral cloning of multi-turn tool use, debugging, and compaction |
| **RL** | 23 | 8,199 tasks | 2,163 screened tasks (2,159 unique images) | Online GRPO against real simulator & compiler verifiers |
| **HWE-Bench** | 6 | — | 417 benchmark tasks | Held-out hardware evaluation (`ibex`, `cva6`, `caliptra-rtl`, `rocket-chip`, `XiangShan`, `opentitan`) |

The complete 90-repository breakdown (including domain classification, profiles, and SFT/RL split) is documented in [repositories.md](repositories.md).

## 2. Two-Tier Environment Abstraction

Building a standalone Dockerfile per PR does not scale across heterogeneous hardware toolchains (Verilator, GHDL, Yosys, CIRCT/MLIR, Chisel/sbt/Mill, Bazel, NuttX cross-compilers, Rust `no_std`). OriGent separates environment construction into two layers (`harness/repos/common.py`):

1. **`ImageBase` (Repository Profile)**: Captures durable, epoch-scoped toolchains (compilers, RTL simulators, synthesis tools, Python/Scala/Rust runtimes), system libraries, and the full Git clone at a canonical workdir (`/workspace/<repo>`). Across 90 repositories, only **148 profiles** are needed.
2. **`ImageDefault` (Prepared Task Snapshot)**: Starts `FROM` a repository profile, checks out the exact `base_sha`, removes `.git` history (preventing future-commit leakage), re-initializes a single-commit baseline repo, runs the case-specific `prepare_script`, and commits the prepared state with its SHA recorded at `/opt/repoenv/base_commit.txt`.

Because every task image in a repository epoch shares the heavy `ImageBase` layers, deduplicated OCI storage reduces disk footprint dramatically across thousands of tasks.

## 3. Harbor Task & Verifier Contract

Every exported task (under `examples/tasks/<instance_id>/` or the Hugging Face task release) follows the **Harbor** task directory format:

```text
<instance_id>/
├── instruction.md            # Problem statement shown to the agent (no gold patch/test leaks)
├── task.toml                 # Resource limits, timeouts, network policy, and container image tag
└── tests/
    ├── baseline_head.txt     # 40-hex SHA of the prepared baseline commit inside the container
    ├── target.sh             # Fails on baseline; passes with a valid fix
    ├── regression.sh         # Passes on both baseline and fixed states
    └── test.sh               # Verifier entrypoint producing binary /logs/verifier/reward.txt
```

### Verification Semantics (`tests/test.sh`)

1. Changes are extracted as a binary Git diff relative to `tests/baseline_head.txt`:
   ```bash
   git add -N -- . >/dev/null 2>&1 || true
   git diff --binary "$baseline" -- . > /logs/verifier/model.patch
   ```
2. If `model.patch` is empty, `reward=0` is written immediately.
3. Otherwise, the verifier runs `tests/target.sh` (timeout `1200s`) followed by `tests/regression.sh` (timeout `1200s`).
4. Binary reward `1` is written to `/logs/verifier/reward.txt` if and only if both scripts exit `0`; otherwise `0`.

## 4. Long-Horizon Agent Loop & Context Compaction

Hardware debugging tasks frequently exceed a single 256K-token context window (e.g., long simulator traces, multi-file RTL/testbench edits, iterative synthesis builds). Both post-training and evaluation use **OpenCode (`1.18.22`)** with:
- **Context budget**: 262,144 tokens (`reserved = 73,728`, triggering automatic compaction at `188,416` tokens).
- **Tool-output pruning disabled** (`prune: false`) so prefix caching and exact TITO token accounting remain valid throughout each segment.
- **Joint summary supervision**: When compaction triggers, the policy itself generates a summary of prior work and resumes in a new segment while preserving container filesystem state.
  - During **SFT**, independent compaction-summary training samples are reconstructed at the exact compaction timestamp (`training/sft/opencode_compaction_request.mjs`) and trained alongside problem-solving segments.
  - During **Online RL**, valid summaries (verified by four admission rules in `training/rl/plugins/hwe_compaction.py`) receive the same trajectory reward and advantage as the solving segments, while later copies injected as context remain masked (`loss_mask = 0`).

## 5. Module Cross-Reference

- **Environment Synthesis**: [environment-synthesis.md](environment-synthesis.md)
- **Datasets & OCI Images**: [datasets-and-oci.md](datasets-and-oci.md)
- **SFT Data & Training**: [sft-training.md](sft-training.md)
- **Online RL (Miles + Harbor)**: [rl-training.md](rl-training.md)
- **Benchmark Evaluation**: [evaluation.md](evaluation.md)
