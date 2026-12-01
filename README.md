<div align="center">

<img src="website/favicon.svg" width="72" alt="OriGent logo">

# OriGent

**Post-Training Hardware Engineering Agents through Scalable Environment Synthesis**

<p>
  <a href="https://arxiv.org/abs/2611.38637"><img alt="arXiv" src="https://img.shields.io/badge/arXiv-2611.38637-b31b1b?logo=arxiv&logoColor=white"></a>
  <a href="https://henry-jessie.github.io/origent/"><img alt="Project Website" src="https://img.shields.io/badge/Project-Website-164f36?logo=githubpages&logoColor=white"></a>
  <a href="https://huggingface.co/collections/henryen/origent"><img alt="Hugging Face" src="https://img.shields.io/badge/Hugging%20Face-Models%20%26%20Data-2b3137?logo=huggingface&logoColor=FFD21E"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/License-Apache--2.0-4a5157"></a>
</p>

<p>
  <a href="#models-and-data">Models &amp; Data</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="docs/environment-synthesis.md">Environment Synthesis</a> ·
  <a href="docs/sft-training.md">SFT</a> ·
  <a href="docs/rl-training.md">Online RL</a> ·
  <a href="docs/evaluation.md">Evaluation</a>
</p>

</div>

<p align="center">
  <img src="docs/assets/hwe-bench-v1.1.png" width="94%" alt="HWE-Bench v1.1 resolve rates of frontier models and OriGent">
</p>
<p align="center"><sub>HWE-Bench v1.1 resolve rate on 417 tasks. OriGent is post-trained from Qwen3.6-35B-A3B; frontier models run in their own agent harnesses. Error bars show the min–max range over three runs.</sub></p>

OriGent turns merged pull requests from 90 open-source hardware repositories into executable agent tasks and uses them to post-train a hardware engineering agent. The tasks span RTL design and IP, hardware DSLs, EDA software, simulation and verification, and embedded firmware. Starting from Qwen3.6-35B-A3B, long-context SFT on teacher trajectories followed by 51 online GRPO updates raises the HWE-Bench v1.1 resolve rate from 40.8% to 74.2%.

> [!NOTE]
> This repository is a sanitized adaptation of the internal codebase used for the training runs: cluster-specific orchestration, credentials, and internal infrastructure hooks have been removed. The environment synthesis, SFT, online GRPO, and evaluation logic are preserved, but the code is not identical to the internal runtime, and some scripts may need local adjustments.

## Results

Evaluated with OpenCode 1.18.22, a 256K context window, 64K max output tokens per turn, and a 6-hour limit per task. OriGent-SFT and OriGent-RL are each run three times.

| Model | HWE-Bench v1.1 (mean solved / 417) | Runs | Gain over base |
| --- | ---: | --- | ---: |
| Qwen3.6-35B-A3B (base) | 40.8% (170.0) | 170 | — |
| OriGent-SFT | 66.8% (278.7) | 272 / 285 / 279 | +26.0 pp |
| **OriGent-RL** | **74.2% (309.3)** | 311 / 312 / 305 | **+33.4 pp** |

Protocol details and evaluation commands are in [docs/evaluation.md](docs/evaluation.md).

## How OriGent Works

### Environment synthesis

<p align="center">
  <img src="docs/assets/environment-synthesis.png" width="86%" alt="OriGent environment synthesis: PR selection funnel and executable task construction">
</p>

Merged pull requests are filtered to about 25k candidates from 90 repositories. For each repository, an LLM agent writes reusable toolchain profiles (148 in total). For each pull request, it restores the pre-change snapshot, builds a target test that fails before the reference repair and passes after it, keeps regression tests that pass on both states, and writes a problem statement that a separate review pass checks. The synthesis run produced 18k+ executable tasks, of which 11,024 are released (8,861 for SFT and 2,163 for RL).

### Post-training

<p align="center">
  <img src="docs/assets/post-training.png" width="72%" alt="OriGent post-training: SFT on teacher trajectories, then online RL on filtered tasks">
</p>

SFT and RL draw tasks from disjoint repositories, and neither overlaps with HWE-Bench. SFT trains on successful DeepSeek-V4.1 Flash trajectories with a 256K context and supervised compaction summaries. The RL set keeps tasks that Qwen3.6-27B solves in one or two of four attempts, plus tasks it never solves that GLM-5.3 can solve in the same image. Online GRPO then runs for 51 synchronous updates on Miles, SGLang, and Harbor.

### What this repository contains

| Component | Paths | Contents |
| --- | --- | --- |
| Environment synthesis | `harness/`, `prompts/`, `skills/`, `scripts/` | Repository templates and toolchain profiles, per-PR case construction with fresh-container verification, problem-statement generation and review, Harbor task export |
| Post-training | `training/sft/`, `training/rl/` | Trajectory conversion with reasoning masks and compaction summaries, Miles SFT recipe, GRPO recipe with TITO, rollout routing replay (R³), MoE router freezing, and Miles/Harbor patches |
| Evaluation and runtime | `evaluation/`, `oci/` | Harbor evaluation runner with OpenCode, daemonless `crun` backend, Hugging Face task download, zstd OCI image verification and restore |

## Models and Data

Model weights, datasets, and deduplicated OCI container images are hosted on Hugging Face; this repository holds code and documentation:

| Repository | Type | Contents | Format | Size |
| --- | --- | --- | --- | ---: |
| [**OriGent-RL**](https://huggingface.co/henryen/OriGent-RL) | Model | Qwen3.6-35B-A3B after SFT and 51 GRPO updates | HF BF16 (34 × 2 GiB shards) | 67 GiB |
| [**OriGent-SFT**](https://huggingface.co/henryen/OriGent-SFT) | Model | Qwen3.6-35B-A3B after long-context SFT | HF BF16 (34 × 2 GiB shards) | 67 GiB |
| [**OriGent-SFT-Data**](https://huggingface.co/datasets/henryen/OriGent-SFT-Data) | Dataset | 8,447 sanitized trajectories (9,060 segments, 61 repos) + 8,861 Harbor tasks (62 repos) | 17 JSONL shards (`trajectories/`) + Harbor v1.3 (`tasks/`) | 3.5 GiB |
| [**OriGent-RL-Data**](https://huggingface.co/datasets/henryen/OriGent-RL-Data) | Dataset | 2,163 Harbor tasks (23 repos) + 2,159 deduplicated container images (9,218 blobs) | Harbor v1.3 (`tasks/`) + OCI 1.1 `tar+zstd` (`images/`) | 707 GiB |

See [docs/datasets-and-oci.md](docs/datasets-and-oci.md) for exact schemas, sanitization guarantees, and image restoration commands.

<details>
<summary><b>Repository layout</b></summary>

```text
origent/
├── .github/workflows/pages.yml # GitHub Actions workflow deploying website/ to GitHub Pages
├── README.md                  # Project overview, results, and quickstart
├── docs/assets/               # Figures used in this README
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

</details>

## Quick Start

### 1. Install

We recommend [uv](https://docs.astral.sh/uv/) to create and manage the Python environment:

```bash
git clone https://github.com/Henry-Jessie/origent.git origent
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
- **High-concurrency evaluation / RL rollouts**: Python >= 3.12 (required by `harbor`), Docker or `crun` + `skopeo` + `umoci`, and OpenCode `1.18.22` (see [docs/evaluation.md](docs/evaluation.md)).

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

### 3. Download RL Tasks and Restore Their Images

The RL tasks come from 23 repositories (listed in [docs/repositories.md](docs/repositories.md)). Download the task definitions and the task-to-image map for one of them, without the 707 GiB `images/` directory:

```bash
python3 oci/download_tasks.py \
  --repo-id henryen/OriGent-RL-Data \
  --output-dir ./OriGent-RL-Data \
  --allow-pattern "tasks/verilator__verilator-*" \
  --allow-pattern instance_to_image.tsv
```

Image references in the OCI archive are opaque tags (`origent-rl:<24-hex>`), so look them up in `instance_to_image.tsv` and stream the matching images into Docker (no intermediate `.tar` files on disk):

```bash
grep '^verilator__verilator-' OriGent-RL-Data/instance_to_image.tsv | cut -f2 | sort -u > verilator-refs.txt

# Check the archive (add --check-digests to re-hash every blob)
python3 oci/oci_images.py verify /path/to/OriGent-RL-Data/images

python3 oci/oci_images.py restore /path/to/OriGent-RL-Data/images \
  --refs-file verilator-refs.txt
```

The SFT tasks in `OriGent-SFT-Data` ship without images; build them from the repository profiles as in step 2 (because rebuilding creates a fresh baseline Git commit Timestamp/SHA at `/opt/repoenv/base_commit.txt`, copy that SHA into the task's `tests/baseline_head.txt` before running its Harbor verifier). Two SFT tasks are bundled under `examples/tasks/` (`antonblanchard__microwatt-pr-101` and `chipsalliance__chisel-pr-1033`) for inspection.

### 4. Run Post-Training or Evaluation

- **Environment synthesis (end-to-end)**: Follow [docs/environment-synthesis.md](docs/environment-synthesis.md).
- **SFT data preparation & 32/64-GPU training**: Follow [docs/sft-training.md](docs/sft-training.md) and `training/sft/recipes/train_sft_qwen36_35ba3b.sh`.
- **Online RL (GRPO with Miles + Harbor)**: Apply `training/rl/patches/miles-origent.patch` and `training/rl/patches/harbor-eval-artifacts.patch`, start the Harbor agent servers, and follow [docs/rl-training.md](docs/rl-training.md).
- **Benchmark evaluation**: Serve a model via SGLang and follow [docs/evaluation.md](docs/evaluation.md).

## Documentation Index

| Document | Contents |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | System overview, data flow, and Harbor task/verifier contract |
| [docs/environment-synthesis.md](docs/environment-synthesis.md) | Environment synthesis stages 0–6 and CLI reference |
| [docs/repositories.md](docs/repositories.md) | All 90 repositories, 148 profiles, domains, workdirs, and SFT/RL split |
| [docs/datasets-and-oci.md](docs/datasets-and-oci.md) | `OriGent-SFT-Data` and `OriGent-RL-Data` schemas, sanitization, and OCI image usage |
| [docs/sft-training.md](docs/sft-training.md) | OpenCode trajectory conversion, 8K reasoning mask, compaction summaries, Miles SFT |
| [docs/rl-training.md](docs/rl-training.md) | Miles/Harbor patches, 5 RL plugins, R³, router freezing, CPU sandbox guard, GRPO |
| [docs/evaluation.md](docs/evaluation.md) | HWE-Bench v1.1 protocol, OpenCode config, `crun` backend |

## License

This repository is licensed under the [Apache License 2.0](LICENSE). Individual upstream hardware repositories, compilers, simulators, and base model checkpoints remain subject to their respective licenses.

## Citation

```bibtex
@article{cui2026origent,
  title   = {OriGent: Post-Training Hardware Engineering Agents through Scalable Environment Synthesis},
  author  = {Fan Cui and Kexing Zhou and Youwei Zhuo},
  journal = {arXiv preprint arXiv:2611.38637},
  year    = {2026},
  url     = {https://arxiv.org/abs/2611.38637}
}
```
