# Datasets & OCI Image Archive Guide

OriGent distributes its large data artifacts — **sanitized SFT trajectories**, **Harbor task definitions**, and **deduplicated OCI container images** — separately from this code repository so Git stays lightweight (~3 MB).

---

## 1. SFT Dataset (`OriGent-SFT-Data`)

`OriGent-SFT-Data` bundles both the sanitized SFT teacher trajectories (`trajectories/`) and the corresponding Harbor task definitions (`tasks/`, `tasks.jsonl`, `instance_to_image.tsv`):

| Subset | Path | Scale | Format / Size |
| --- | --- | --- | --- |
| **Teacher Trajectories** | `trajectories/train-*.jsonl` | 8,447 tasks / 9,060 segments / 475,755 assistant turns (435,966 after 8K mask; 61 repos) | 17 JSONL shards, 3.2 GiB |
| **Harbor Tasks & Tests** | `tasks/<instance_id>/`, `tasks.jsonl` | 8,861 verified tasks (62 repos, 8,837 unique images) | Harbor v1.3, 325 MiB |

Every retained trajectory is synthesized with DeepSeek-V4.1 Flash inside OpenCode `1.18.22` and passes both `target.sh` and `regression.sh` with `<= 300` assistant turns, `< 2` compactions, and no external network access.

> **Relationship to the 9,664 training segments in [sft-training.md](sft-training.md):** The released `OriGent-SFT-Data/trajectories/` shards contain the **9,060** interaction segments across **8,447** tasks (no standalone compaction-summary rows). The released `OriGent-SFT` checkpoint additionally included **610** standalone compaction-summary samples extracted from the raw OpenCode SQLite databases, and dropped 3 over-262K segments plus 3 trailing batch-alignment segments (`9,054 + 610 = 9,664` segments across `8,444` tasks; `906` updates over 3 epochs). Converting `OriGent-SFT-Data/trajectories/` directly via `render_v3_sft_tokens.py` yields the interaction segments only (~9,057 segments after the 262K filter, ~849 updates over 3 epochs).

### JSONL Record Schema

Each line in `trajectories/train-XXXXX-of-00017.jsonl` is one training segment:

```json
{
  "messages": [
    { "role": "system", "content": "...", "step_loss_mask": 0 },
    { "role": "user", "content": "<problem statement>", "step_loss_mask": 0 },
    {
      "role": "assistant",
      "reasoning_content": "...",
      "content": "...",
      "tool_calls": [
        { "id": "call_...", "type": "function", "function": { "name": "bash", "arguments": { "command": "..." } } }
      ],
      "step_loss_mask": 1
    },
    { "role": "tool", "tool_call_id": "call_...", "content": "...", "step_loss_mask": 0 }
  ],
  "tools": [ ... ],
  "metadata": {
    "instance_id": "antonblanchard__microwatt-pr-101",
    "segment_id": "antonblanchard__microwatt-pr-101::compact-1",
    "segment_index": 0,
    "segment_count": 2,
    "repo": "antonblanchard/microwatt",
    "number": 101,
    "base_commit": "<40-hex-sha>",
    "teacher": "DeepSeek V4.1 Flash 1017"
  }
}
```

### Sanitization & Converting to Miles Training Format

All released shards are sanitized to remove credentials, host/cluster fingerprints, and internal endpoints; any modified `assistant` turn has `step_loss_mask` set to `0` so every supervised token (`step_loss_mask == 1`) remains verbatim teacher output.

To convert downloaded Hugging Face trajectory shards directly into Miles `train.jsonl` + `canonical-tokens.u32` (with 8K reasoning masking and 256K sequence filtering):

```bash
python3 training/sft/render_v3_sft_tokens.py \
  --input /path/to/OriGent-SFT-Data/trajectories \
  --tokenizer /path/to/Qwen3.6-35B-A3B \
  --output-dir ./train_data \
  --max-reasoning-tokens 8192 \
  --max-seq-len 262144 \
  --workers 16
```

Pass `TRAIN_DATA=./train_data/train.jsonl` directly to `training/sft/recipes/train_sft_qwen36_35ba3b.sh` (see [sft-training.md](sft-training.md)).

---

## 2. RL Dataset (`OriGent-RL-Data`: 2,163 Tasks + 2,159 OCI Images)

`OriGent-RL-Data` bundles the screened RL Harbor tasks (`tasks/`, `train.jsonl`, `instance_to_image.tsv`, 97 MB) and their deduplicated `tar+zstd` OCI 1.1 container images (`images/`, 707 GiB across 9,218 blobs), sourced exclusively from **23 repositories disjoint from SFT and HWE-Bench** (see [repositories.md](repositories.md)):
- **Candidate pool**: 8,199 verified tasks across 23 repositories.
- **Difficulty screening**: Each candidate is attempted up to 4 times by `Qwen3.6-27B` (early-stopped once 3 valid passes occur):
  - `1/4` passed: **649 tasks** retained
  - `2/4` passed: **809 tasks** retained
  - `0/4` passed **and** solved by `GLM-5.3` in the exact same prepared image digest: **705 tasks** retained
  - **Total RL training set**: **2,163 tasks** backed by **2,159 unique OCI images**.

Each RL prompt row in `train.jsonl` references a Harbor task directory and its OCI image/digest so Miles + Harbor can launch fresh containers during online rollouts.

---

## 3. Downloading & Materializing Harbor Tasks

Use `oci/download_tasks.py` to fetch Harbor task directories from Hugging Face Datasets. Because `snapshot_download` preserves repository paths inside `--output-dir`, downloaded tasks land under `<output-dir>/tasks/<instance_id>/`. Passing `--allow-pattern` lets you download only the task definitions (and `instance_to_image.tsv` / `train.jsonl`) from `OriGent-RL-Data` without pulling the 707 GiB `images/` layout:

```bash
# Download RL task definitions for one RL repository (e.g., verilator) plus the image map
python3 oci/download_tasks.py \
  --repo-id henryen/OriGent-RL-Data \
  --output-dir ./OriGent-RL-Data \
  --allow-pattern "tasks/verilator__verilator-*" \
  --allow-pattern instance_to_image.tsv
```

If your restored container images use local tags or a private registry prefix, pass `--image-map` pointing to the downloaded `instance_to_image.tsv` (two tab-separated columns, no header: `instance_id<TAB>docker_image`) to inject `docker_image = "..."` into every `task.toml` automatically:

```bash
python3 oci/download_tasks.py \
  --repo-id henryen/OriGent-RL-Data \
  --output-dir ./OriGent-RL-Data \
  --allow-pattern "tasks/*" \
  --allow-pattern instance_to_image.tsv \
  --allow-pattern train.jsonl \
  --image-map ./OriGent-RL-Data/instance_to_image.tsv
```

Two complete, ready-to-inspect Harbor tasks (from the SFT pool) are included directly in this repo under `examples/tasks/`. When rebuilding SFT task images from repository templates (which generates a fresh baseline Git commit SHA at `/opt/repoenv/base_commit.txt`), copy `/opt/repoenv/base_commit.txt` into `tests/baseline_head.txt` before running the Harbor verifier on downloaded `OriGent-SFT-Data/tasks/` directories.

---

## 4. Deduplicated OCI Image Archive (`oci/oci_images.py`)

Because thousands of prepared task images share identical repository base toolchain layers (`ImageBase`), `OriGent-RL-Data/images/` packages container images as a **single deduplicated OCI Image Layout** where each shared layer blob is stored once:

```text
OriGent-RL-Data/images/
├── oci-layout                 # {"imageLayoutVersion": "1.0.0"}
├── index.json                 # Manifest descriptors with org.opencontainers.image.ref.name
└── blobs/sha256/              # Content-addressed configs, manifests, and tar+zstd layers
```

### Inspect, Verify, and Restore into Docker

`oci/oci_images.py` handles both `application/vnd.oci.image.layer.v1.tar+zstd` and `application/vnd.oci.image.layer.v1.tar+gzip` layers and streams decompressed tarballs directly into `docker load` without creating temporary `.tar` files on disk.

Image references in `OriGent-RL-Data/images/index.json` are opaque hash tags (`origent-rl:<24-hex>`), so resolve repository names to image refs via `instance_to_image.tsv`:

```bash
# 1. List available image references (or filter by hex prefix)
python3 oci/oci_images.py list /path/to/OriGent-RL-Data/images | head -n 20

# 2. Fast structural & file-size check across index.json
python3 oci/oci_images.py verify /path/to/OriGent-RL-Data/images

# 3. Full cryptographic SHA-256 verification of all blobs
python3 oci/oci_images.py verify /path/to/OriGent-RL-Data/images --check-digests --workers 8

# 4. Look up refs for one RL repository (e.g., verilator) and restore them in batches
grep '^verilator__verilator-' /path/to/OriGent-RL-Data/instance_to_image.tsv \
  | cut -f2 | sort -u > verilator-refs.txt

python3 oci/oci_images.py restore /path/to/OriGent-RL-Data/images \
  --refs-file verilator-refs.txt \
  --batch-size 16

# 5. Or restore a single ref / all 2,159 images into local Docker
python3 oci/oci_images.py restore /path/to/OriGent-RL-Data/images --ref origent-rl:<24-hex>
python3 oci/oci_images.py restore /path/to/OriGent-RL-Data/images --all
```

### Using OCI Archives Without Docker (`crun` Backend)

On multi-node HPC/GPU clusters where Docker daemon privileges or overlayfs overhead become bottlenecks, OriGent runs tasks directly from OCI layouts via `skopeo` + `umoci` + `crun` (`evaluation/tmax_runtime/` and `training/rl/cpu_runtime/`). See [rl-training.md](rl-training.md) and [evaluation.md](evaluation.md).
