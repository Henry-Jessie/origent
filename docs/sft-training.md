# Supervised Fine-Tuning (SFT) Guide

OriGent SFT fine-tunes **Qwen3.6-35B-A3B** up to **262,144 tokens** using multi-turn OpenCode trajectories with turn-level reasoning masking and explicit context-compaction summary samples.

All SFT preprocessing scripts, rollout adapters, assets, and launch recipes live under `training/sft/`.

---

## 1. Software Stack (Pinned Revisions)

Our production SFT and RL runs use the following pinned upstream revisions:

| Component | Upstream Repository | Revision |
| --- | --- | --- |
| Miles | `radixark/miles` | `97122c1ed1b7b27a547662057d30ad981128e83e` |
| Megatron-LM | `radixark/Megatron-LM` | `73b54618f7e58e0f25f619bcfecbe2640765475a` |
| Megatron-Bridge | `radixark/Megatron-Bridge` | `40b930897717941cfe2bd9806f417e28bf1bfa65` |
| FlashQLA | `QwenLM/FlashQLA` | `7c7dfe16416ad21b1d03258189fc8d3b8460ae06` |
| mbridge | `ISEEKYAN/mbridge` | `89eb10887887bc74853f89a4de258c0702932a1c` |
| Emerging-Optimizers | `NVIDIA-NeMo/Emerging-Optimizers` | `v0.3.0` |

Apply `training/rl/patches/miles-origent.patch` to `radixark/miles@97122c1ed1b7b27a547662057d30ad981128e83e` before running SFT or RL: it installs the bounded-memory chunked cross-entropy module (`sft_ce.py`) required for 256K SFT as well as the online GRPO extensions.

```bash
git clone https://github.com/radixark/miles.git
cd miles
git checkout 97122c1ed1b7b27a547662057d30ad981128e83e
git apply /path/to/origent/training/rl/patches/miles-origent.patch
```

---

## 2. SFT Data Processing Pipeline (`training/sft/`)

### Quick Path: From `OriGent-SFT-Data` Shards to Miles SFT Input

If you downloaded `OriGent-SFT-Data` (`trajectories/train-*.jsonl`), render `train.jsonl` and `canonical-tokens.u32` directly in one command:

```bash
python3 training/sft/render_v3_sft_tokens.py \
  --input /path/to/OriGent-SFT-Data/trajectories \
  --tokenizer /path/to/Qwen3.6-35B-A3B \
  --output-dir ./train_data \
  --max-reasoning-tokens 8192 \
  --max-seq-len 262144 \
  --workers 16
```

### Full Raw-Rollout Pipeline Components

If you are generating fresh teacher trajectories from OpenCode SQLite databases (requires `node >= 18` for `opencode_compaction_request.mjs`):

| File | Responsibility |
| --- | --- |
| `render_v3_sft_tokens.py` | Converts public v3 JSONL shards directly to Miles `train.jsonl` + `canonical-tokens.u32`. |
| `network_filter.py` | Detects and excludes trajectories with external network access attempts (preventing upstream patch lookup). |
| `export_hwe_model_independent_trajectories.py` | Exports OpenCode trial SQLite databases into model-independent chat trajectories. |
| `build_opencode_db_miles_sft.py` | Extracts multi-segment trajectories directly from OpenCode SQLite DBs with finish-reason and tool-error checks. |
| `opencode_compaction_request.mjs` | Reconstructs exact pre-compaction input history at the compaction timestamp using OpenCode's native JS serialization (requires `node >= 18`). |
| `build_hwe_sft_summary_8k.py` | Applies the **8K reasoning mask + independent compaction-summary extraction** rule from raw OpenCode DBs and builds canonical token/mask files. |
| `hwe_native_sft_tokens.py` | Tokenizes trajectories with the target Qwen tokenizer and aligns `step_loss_mask` to exact token spans. |
| `prepare_hwe_sft_whole_view.py` | Produces whole-sequence canonical token views for Miles (`whole_sft_rollout.py`). |
| `verify_hwe_sft_summary_8k.py` | Verifies sequence lengths (`<= 262,144`), mask integrity, compaction inputs, and non-zero supervision across every segment. |
| `whole_sft_rollout.py` | Miles `--rollout-function-path` adapter feeding canonical SFT segments directly into Megatron training. |
| `retain_checkpoints.py` | Post-save hook (`retain_latest_two`) keeping disk usage bounded during long multi-node runs. |
| `assets/` | Pinned OpenCode system prompt (`opencode-system-base.txt`), tool schemas (`opencode-tools.json`), and compaction template (`opencode-1.18.22-compaction.json`). |

### Turn-Level Loss Masking Rules

An assistant turn is masked out **in full** (`step_loss_mask = 0`, while still kept as context for later turns) when any of the following holds:
1. **Tool-invocation error** (framework `state.status == "error"` — note that normal compiler/simulator failures inside `bash` output are **not** masked so the agent learns iterative debugging).
2. **Incomplete generation** (`finish` not in `{"stop", "tool-calls"}`).
3. **Empty reasoning content** (`reasoning_content` empty).
4. **Overly verbose reasoning**: reasoning exceeding **8,192 tokens**.
5. **Sanitized assistant turn**: in `OriGent-SFT-Data`, any assistant turn altered by a privacy/host-fingerprint rule already has `step_loss_mask = 0`.

> **Why empty reasoning must mask the entire turn on Qwen3.6:** In Qwen3.6's chat template, an empty thinking block in history renders `<think>\n</think>\n\n` as tokens `[248068, 271, 248069]`, whereas the generation prompt `<think>\n` tokenizes as `[248068, 198]`. Because token-level prefix alignment breaks at `271` vs. `198`, masking only the empty `<think>` span corrupts the boundary. Masking the entire empty-reasoning assistant turn cleanly avoids boundary mismatch.

### Independent Compaction-Summary Samples

When OpenCode triggers context compaction during a teacher trajectory:
- The summary generation is extracted as an **independent training sample** using the compaction system prompt, exact pre-compaction message history (serialized via `opencode_compaction_request.mjs`), and empty `tools`, supervising the teacher's summary reasoning and text.
- The subsequent problem-solving segment includes the summary as read-only context (`step_loss_mask = 0`) and supervises the continuation turns.

### Dataset Summary (`OriGent-SFT`)

| Source | Tasks | Segments | Input Tokens / Epoch | Supervised Tokens / Epoch | 3-Epoch Updates (GBS=32) |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Released `OriGent-SFT` training run** (incl. 610 compaction summaries from raw OpenCode DBs) | 8,444 | 9,664 | 1.07B | 256.3M | 906 |
| **Direct conversion of public `OriGent-SFT-Data/trajectories/`** (`render_v3_sft_tokens.py`) | 8,444 | ~9,057 (interaction segments only) | ~1.0B | ~255M | 849 (`floor(3 * N / 32)`) |

> **Note on the two segment counts:** `OriGent-SFT-Data/trajectories/` releases the **9,060** sanitized interaction segments across **8,447** tasks (3 segments exceed 262,144 tokens and are dropped during tokenization, and 3 trailing segments are dropped for batch alignment in the 906-step run). Reconstructing the 610 standalone compaction-summary samples with `build_hwe_sft_summary_8k.py` requires the raw pre-compaction OpenCode SQLite databases and cannot be run directly on the public JSONL shards alone. When training directly from `OriGent-SFT-Data/trajectories/`, set `NUM_ROLLOUT` from the segment count printed in `./train_data/summary.json` (e.g., `849` for 3 epochs at `GBS=32`).

---

## 3. Running SFT Training

### Step 1: Convert Base Model to Megatron `torch_dist`

Follow Miles / Megatron-Bridge documentation to convert `Qwen3.6-35B-A3B` Hugging Face weights into a Megatron `torch_dist` checkpoint directory (`TORCH_DIST_CKPT`).

### Step 2: Launch Multi-Node Miles SFT

Start a Ray cluster across 4 nodes (32 H100 GPUs, `DP=1`) or 8 nodes (64 H100 GPUs, `DP=2`) with `PYTHONPATH=/path/to/origent/training/sft` exported in the Ray worker environment (trainer workers receive `CUDA_DEVICE_MAX_CONNECTIONS=1` via `--train-env-vars`), then launch `training/sft/recipes/train_sft_qwen36_35ba3b.sh`:

```bash
export MILES_DIR=/path/to/miles
export HF_CKPT=/path/to/Qwen3.6-35B-A3B
export TORCH_DIST_CKPT=/path/to/Qwen3.6-35B-A3B_torch_dist
export TRAIN_DATA=/path/to/train_data/train.jsonl
export RUN_DIR=/path/to/runs/origent-sft
export ACTOR_NUM_NODES=8     # 8 nodes = 64 H100 (DP=2); 4 nodes = 32 H100 (DP=1)
export NUM_ROLLOUT=849       # 3 epochs over ~9,057 public segments (906 when incl. 610 DB summaries)

bash training/sft/recipes/train_sft_qwen36_35ba3b.sh
```

> **Checkpoint directory numbering:** Miles passes a 0-indexed `rollout_id` (`0 .. NUM_ROLLOUT - 1`) to `--save-hf "${RUN_DIR}/hf/step_{rollout_id}"` and `retain_checkpoints.py`, so the 906th update exports to `hf/step_905` (and the 849th update to `hf/step_848`).

### Key Hyperparameters

| Setting | Value |
| --- | --- |
| Parallelism (64 GPUs) | `TP=2, PP=4, CP=4, DP=2, EP=8, ETP=1` (`--sequence-parallel`) |
| Context / Dynamic Batching | `seq_length=262,144`, `max_tokens_per_gpu=32,768`, `log_probs_chunk_size=1024` |
| Backends | `--linear-attention-backend fla`, `--attention-backend flash`, `--moe-flex-dispatcher-backend deepep` |
| Recompute | `full / uniform / 1 layer` + `--recompute-loss-function` |
| Batch & Schedule | `GBS=32`, `MBS=1`, 3 epochs, cosine LR `1e-5 → 1e-6` (5% warmup) |
| Optimizer | Adam (`β1=0.9, β2=0.95`, `wd=0.01`, `clip_grad=1.0`), FP32 main params/grads, BF16 Adam states |

---

## 4. Exporting SFT Checkpoints for Inference / RL Initialization

> **Important (Qwen3.6-35B-A3B frozen keys):** Megatron text-only exports (`--save-hf`) omit the **352 frozen multimodal/MTP tensors** (333 visual + 19 MTP keys) present in the base `Qwen3.6-35B-A3B` Hugging Face checkpoint. Before serving the checkpoint with SGLang or initializing online RL (`HF_INIT_CKPT`), merge those 352 unchanged safetensors keys back from the base HF checkpoint and update `model.safetensors.index.json`.
