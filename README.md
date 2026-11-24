# OriGent: Post-Training Hardware Engineering Agents through Scalable Environment Synthesis

<p align="center">
  <a href="#models-data-and-code">Models &amp; Datasets</a> &bull;
  <a href="#repository-structure">Repository Map</a> &bull;
  <a href="#quick-start">Quick Start</a> &bull;
  <a href="docs/environment-synthesis.md">Synthesis Pipeline</a> &bull;
  <a href="docs/sft-training.md">SFT</a> &bull;
  <a href="docs/rl-training.md">Online RL</a> &bull;
  <a href="docs/evaluation.md">Evaluation</a>
</p>

> [!NOTE]
> **Release note:** This public repository has been sanitized and partially adapted from the internal codebase used during our actual training runs (for example, removing cluster-specific orchestration, credentials, and internal infrastructure hooks). While it preserves the core environment synthesis, SFT, online GRPO, and evaluation logic, it is not identical to the exact internal runtime, so actual usage may differ in practice and some scripts may require local adjustments for your environment.

**OriGent** is an open-source framework, dataset suite, and post-training recipe for building repository-level **hardware engineering agents** across RTL design & IP, hardware DSLs, EDA toolchains, simulation/verification, and embedded firmware.

Key components in this repository:
1. **Scalable Environment Synthesis Pipeline** (`harness/`, `prompts/`, `skills/`, `scripts/`): Separates reusable repository-level toolchain **profiles** (90 hardware repositories, 148 profiles) from per-PR test/preparation construction, 4-stage fresh-container verification, independent problem-statement generation & review, and Harbor task export.
2. **Post-Training Code & Recipes** (`training/sft/`, `training/rl/`): Long-context (256K) supervised fine-tuning with turn-level reasoning masking and joint compaction-summary extraction, plus synchronous online **GRPO** on **Miles + SGLang + Harbor** featuring Token-In-Token-Out (TITO), Rollout Routing Replay ($R^3$), joint context-compaction supervision, prompt-mean normalization, repetition/NaN guards, and MoE router freezing.
3. **Evaluation & OCI Runtime Tooling** (`evaluation/`, `oci/`): Fixed-task Harbor evaluation runner with OpenCode, daemonless `crun` OCI container backend, Hugging Face task loader, and streaming zstd OCI image restore/verification CLI.

---

## Key Results

### HWE-Bench v1.1 (417 Tasks) — Open-Source Release Line

Models post-trained from **Qwen3.6-35B-A3B** using DeepSeek-V4.1 Flash teacher trajectories (SFT) followed by online GRPO on 2,163 held-out repository tasks (evaluated with OpenCode 1.18.22, 256K context, 64K max output, 6h budget):

| Model | HWE-Bench v1.1 (Mean / 417) | Runs | Gain vs. Base |
| --- | ---: | --- | ---: |
| Qwen3.6-35B-A3B (Base) | 40.8% (170.0) | 170 | — |
| **OriGent-SFT** | 66.8% (278.7) | 272 / 285 / 279 | +26.0 pp |
| **OriGent-RL** | **74.2% (309.3)** | 311 / 312 / 305 | **+33.4 pp** |

> See [docs/evaluation.md](docs/evaluation.md) for protocol details and evaluation commands.

---

## Models, Data, and Code

Model weights, datasets, and deduplicated OCI container images are distributed separately on Hugging Face so this Git repository stays lightweight (~3 MB):

| Repository | Type | Contents | Format | Size |
| --- | --- | --- | --- | ---: |
| **OriGent-RL** | Model | 35B-A3B MoE (74.2% on HWE-Bench v1.1, after 51 GRPO updates) | HF BF16 (34 × 2 GiB shards) | 67 GB |
| **OriGent-SFT** | Model | 35B-A3B MoE (66.8% on HWE-Bench v1.1, after 906 SFT updates) | HF BF16 (34 × 2 GiB shards) | 67 GB |
| **OriGent-SFT-Data** | Dataset | 8,447 sanitized trajectories (9,060 segments, 61 repos) + 8,861 Harbor tasks (62 repos) | 17 JSONL shards (`trajectories/`) + Harbor v1.3 (`tasks/`) | 3.7 GB |
| **OriGent-RL-Data** | Dataset | 2,163 Harbor tasks (23 repos) + 2,159 deduplicated container images (9,218 blobs) | Harbor v1.3 (`tasks/`) + OCI 1.1 `tar+zstd` (`images/`) | 707 GiB |

See [docs/datasets-and-oci.md](docs/datasets-and-oci.md) for exact schemas, sanitization guarantees, and image restoration commands.

---

## Repository Structure

```text
origent/
├── .github/workflows/pages.yml # GitHub Actions workflow deploying website/ to GitHub Pages
├── README.md                  # Project overview, results, and quickstart
├── LICENSE                    # Apache-2.0
├── pyproject.toml             # Python packaging & optional dependency groups
├── website/                   # Static project website (deployed via GitHub Pages)
├── docs/
│   ├── architecture.md        # End-to-end architecture & Harbor/verifier contract
│   ├── environment-synthesis.md # Step-by-step synthesis walkthrough (Stages 0–6)
│   ├── repositories.md        # Complete 90-repository / 148-profile catalog (SFT/RL split)
│   ├── datasets-and-oci.md    # Dataset schemas, sanitization, and OCI image usage
│   ├── sft-training.md        # SFT data pipeline (8K mask + compaction) & Miles recipe
│   ├── rl-training.md         # Online RL (Miles + Harbor + R3 + router freeze + plugins)
│   └── evaluation.md          # HWE-Bench v1.1 protocol, OpenCode config, `crun` backend
├── harness/
│   └── repos/                 # 90 repository templates + common.py (148 toolchain profiles)
├── prompts/
│   ├── profile_generation/    # Unified repository profile authoring prompt
│   ├── case_config/           # Common case-configuration prompt + 90 repo addenda
│   └── psgen/                 # Problem-statement generation & independent review prompts
├── skills/
│   └── repo-template/         # Agent skill & authoritative case-validation contract
├── scripts/                   # Environment synthesis CLI pipeline (PR fetch -> Harbor export)
├── training/
│   ├── sft/                   # 8K reasoning mask, compaction-summary extractor, Miles SFT recipe
│   └── rl/                    # Miles-Harbor bridge, 5 RL plugins, Miles patches, CPU runtime, GRPO recipe
├── evaluation/                # Harbor eval runner, OpenCode adapter, daemonless crun backend
├── oci/                       # zstd OCI verify/restore CLI & Hugging Face task materializer
└── examples/                  # Candidate JSONL/CSV schemas + 2 complete sample Harbor tasks
```

---

## Quick Start

### 1. Install

We recommend [uv](https://docs.astral.sh/uv/) to create and manage the Python environment:

```bash
git clone <REPO_URL> origent
cd origent
uv venv
source .venv/bin/activate
uv pip install -e .

# Optional extras depending on your workflow:
uv pip install -e ".[hf]"    # Hugging Face task download
uv pip install -e ".[eval]"  # Harbor evaluation runner
uv pip install -e ".[sft]"   # SFT dataset preprocessing & token alignment
uv pip install -e ".[rl]"    # Online RL runtime dependencies
```

System prerequisites by stage:
- **Environment synthesis & Docker restore**: Python >= 3.10, `uv`, Docker Engine, `git`, `zstd`, and Codex CLI (for automated agent stages).
- **SFT / Online RL training**: Multi-node NVIDIA H100 80GB cluster, Ray, pinned `miles` + `Megatron-LM` + `sglang` (see [docs/sft-training.md](docs/sft-training.md) and [docs/rl-training.md](docs/rl-training.md)).
- **High-concurrency evaluation / RL rollouts**: Either Docker or daemonless `crun` + `skopeo` + `umoci` + OpenCode `1.18.22` (see [docs/evaluation.md](docs/evaluation.md)).

### 2. Render and Build a Hardware Repository Environment

Any of the 90 repositories and 148 profiles listed in [docs/repositories.md](docs/repositories.md) can be rendered directly to a Docker build context:

```bash
# Render a repository base toolchain profile (e.g., CIRCT)
python3 scripts/render_repo_template.py \
  --template harness.repos.cpp.circt:template \
  --profile gcc12-exact-llvm \
  --output-dir build/circt-gcc12 \
  --metadata-json build/circt-gcc12/meta.json

docker build --network host -t hwe-circt-gcc12-exact-llvm:v1 build/circt-gcc12
```

To render a commit-specific prepared environment (`ImageDefault`) on top of the base profile, add `--base-commit <40-hex-sha>` (and optionally `--prepare-script prepare.sh`).

### 3. Restore Pre-Built Task Images from `OriGent-RL-Data`

After downloading `OriGent-RL-Data/images`, restore individual, batched, or all task images directly into Docker via streaming decompression (no intermediate `.tar` files on disk):

```bash
# List available images matching a pattern
python3 oci/oci_images.py list /path/to/OriGent-RL-Data/images --filter 'chisel|microwatt'

# Verify archive integrity (add --check-digests for full SHA-256 verification)
python3 oci/oci_images.py verify /path/to/OriGent-RL-Data/images

# Stream one or more images into local Docker (or pass --all)
python3 oci/oci_images.py restore /path/to/OriGent-RL-Data/images \
  --ref <image-tag>
```

### 4. Download Harbor Tasks from Hugging Face

```bash
python3 oci/download_tasks.py \
  --repo-id <HF_ORG>/OriGent-RL-Data \
  --output-dir ./tasks \
  --allow-pattern "tasks/antonblanchard__microwatt-*"
```

Two complete sample tasks are already bundled under `examples/tasks/` (`antonblanchard__microwatt-pr-101` and `chipsalliance__chisel-pr-1033`) for inspection.

### 5. Run Post-Training or Evaluation

- **Environment synthesis (end-to-end)**: Follow [docs/environment-synthesis.md](docs/environment-synthesis.md).
- **SFT data preparation & 32/64-GPU training**: Follow [docs/sft-training.md](docs/sft-training.md) and `training/sft/recipes/train_sft_qwen36_35ba3b.sh`.
- **Online RL (GRPO with Miles + Harbor)**: Apply `training/rl/patches/miles-origent.patch` and `training/rl/patches/harbor-eval-artifacts.patch`, start the Harbor agent servers, and follow [docs/rl-training.md](docs/rl-training.md).
- **Benchmark evaluation**: Serve a model via SGLang and follow [docs/evaluation.md](docs/evaluation.md).

---

## Documentation Index

| Document | Contents |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | System overview, data flow, and Harbor task/verifier contract |
| [docs/environment-synthesis.md](docs/environment-synthesis.md) | Complete 6-stage environment synthesis pipeline & CLI reference |
| [docs/repositories.md](docs/repositories.md) | All 90 repositories, 148 profiles, domains, workdirs, and SFT/RL split |
| [docs/datasets-and-oci.md](docs/datasets-and-oci.md) | `OriGent-SFT-Data` and `OriGent-RL-Data` schemas, sanitization, and OCI image usage |
| [docs/sft-training.md](docs/sft-training.md) | OpenCode trajectory conversion, 8K reasoning mask, compaction summaries, Miles SFT |
| [docs/rl-training.md](docs/rl-training.md) | Miles/Harbor patches, 5 RL plugins, $R^3$, router freezing, CPU sandbox guard, GRPO |
| [docs/evaluation.md](docs/evaluation.md) | HWE-Bench v1.1 protocol, OpenCode config, `crun` backend |

---

## License

This repository is licensed under the [Apache License 2.0](LICENSE). Individual upstream hardware repositories, compilers, simulators, and base model checkpoints remain subject to their respective licenses.

## Citation

```bibtex
@misc{cui2026origent,
  title  = {OriGent: Post-Training Hardware Engineering Agents through Scalable Environment Synthesis},
  author = {Fan Cui and Kexing Zhou and Youwei Zhuo},
  year   = {2026}
}
```
