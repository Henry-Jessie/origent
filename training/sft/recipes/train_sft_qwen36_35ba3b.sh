#!/usr/bin/env bash
# OriGent Supervised Fine-Tuning (SFT) recipe for Qwen3.6-35B-A3B on Miles + Megatron-LM.
#
# Matches the production 64-GPU (8x8 H100) / 32-GPU (4x8 H100) long-context SFT recipe:
#   - 262,144 context window, dynamic batching (32,768 max tokens/GPU)
#   - TP=2, PP=4, CP=4, EP=8, ETP=1 (DP=2 on 64 GPUs; DP=1 on 32 GPUs)
#   - GBS=32 segments, MBS=1, 3 epochs, cosine LR 1e-5 -> 1e-6 (5% warmup)
#   - Turn-level loss masking (empty / >8,192-token reasoning or tool errors masked to 0)
#   - Independent compaction-summary samples included in train.jsonl
#
# Prerequisites:
#   1. Install radixark/miles @ 97122c1ed1b7b27a547662057d30ad981128e83e + Megatron-LM
#      (see docs/sft-training.md for exact pinned dependency revisions).
#   2. Prepare canonical train.jsonl via training/sft/build_hwe_sft_summary_8k.py.
#   3. Convert HF Qwen3.6-35B-A3B checkpoint to Megatron torch_dist format.
#   4. Start a Ray cluster spanning ACTOR_NUM_NODES x 8 H100 GPUs.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
MILES_DIR="${MILES_DIR:?Set MILES_DIR to your Miles checkout directory}"
HF_CKPT="${HF_CKPT:?Set HF_CKPT to the Qwen3.6-35B-A3B HF checkpoint path}"
TORCH_DIST_CKPT="${TORCH_DIST_CKPT:?Set TORCH_DIST_CKPT to the Megatron torch_dist checkpoint path}"
TRAIN_DATA="${TRAIN_DATA:?Set TRAIN_DATA to train_data/train.jsonl}"
RUN_DIR="${RUN_DIR:?Set RUN_DIR to the output run directory}"

ACTOR_NUM_NODES="${ACTOR_NUM_NODES:-8}"       # 8 nodes = 64 GPUs (DP=2); 4 nodes = 32 GPUs (DP=1)
GPUS_PER_NODE="${GPUS_PER_NODE:-8}"
NUM_ROLLOUT="${NUM_ROLLOUT:-906}"             # 3 epochs: ceil(3 * num_segments / 32)
SAVE_INTERVAL="${SAVE_INTERVAL:-30}"
SEED="${SEED:-20260909}"
ROLLOUT_SEED="${ROLLOUT_SEED:-42}"

export CUDA_DEVICE_MAX_CONNECTIONS=1
export PYTHONPATH="${REPO_ROOT}/training/sft:${PYTHONPATH:-}"
mkdir -p "${RUN_DIR}/checkpoints" "${RUN_DIR}/hf" "${RUN_DIR}/tensorboard"

python3 "${MILES_DIR}/train.py" \
  --spec miles_plugins.models.qwen3_5 get_qwen3_5_spec \
  --disable-bias-linear \
  --qk-layernorm \
  --group-query-attention \
  --num-attention-heads 16 \
  --num-query-groups 2 \
  --kv-channels 256 \
  --num-layers 40 \
  --hidden-size 2048 \
  --ffn-hidden-size 512 \
  --normalization RMSNorm \
  --apply-layernorm-1p \
  --position-embedding-type rope \
  --norm-epsilon 1e-6 \
  --rotary-percent 0.25 \
  --swiglu \
  --untie-embeddings-and-output-weights \
  --vocab-size 248320 \
  --rotary-base 10000000 \
  --moe-ffn-hidden-size 512 \
  --moe-shared-expert-intermediate-size 512 \
  --moe-router-score-function softmax \
  --moe-token-dispatcher-type flex \
  --moe-flex-dispatcher-backend deepep \
  --moe-router-topk 8 \
  --moe-layer-freq '[1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1]' \
  --num-experts 256 \
  --moe-grouped-gemm \
  --moe-token-drop-policy probs \
  --moe-router-dtype fp32 \
  --moe-permute-fusion \
  --moe-aux-loss-coeff 0 \
  --attention-output-gate \
  --moe-shared-expert-gate \
  --hf-checkpoint "${HF_CKPT}" \
  --load "${TORCH_DIST_CKPT}" \
  --save "${RUN_DIR}/checkpoints" \
  --save-interval "${SAVE_INTERVAL}" \
  --save-hf "${RUN_DIR}/hf/step_{rollout_id}" \
  --custom-megatron-post-save-hook-path retain_checkpoints.retain_latest_two \
  --rollout-function-path whole_sft_rollout.WholeSFTRollout \
  --prompt-data "${TRAIN_DATA}" \
  --input-key input \
  --metadata-key metadata \
  --rollout-shuffle \
  --loss-type sft_loss \
  --rollout-batch-size 32 \
  --global-batch-size 32 \
  --micro-batch-size 1 \
  --n-samples-per-prompt 1 \
  --num-rollout "${NUM_ROLLOUT}" \
  --start-rollout-id 0 \
  --calculate-per-token-loss \
  --disable-compute-advantages-and-returns \
  --debug-train-only \
  --actor-num-nodes "${ACTOR_NUM_NODES}" \
  --actor-num-gpus-per-node "${GPUS_PER_NODE}" \
  --num-gpus-per-node "${GPUS_PER_NODE}" \
  --tensor-model-parallel-size 2 \
  --pipeline-model-parallel-size 4 \
  --context-parallel-size 4 \
  --expert-model-parallel-size 8 \
  --expert-tensor-parallel-size 1 \
  --sequence-parallel \
  --seq-length 262144 \
  --max-position-embeddings 262144 \
  --qkv-format thd \
  --recompute-granularity full \
  --recompute-method uniform \
  --recompute-num-layers 1 \
  --use-dynamic-batch-size \
  --max-tokens-per-gpu 32768 \
  --log-probs-chunk-size 1024 \
  --recompute-loss-function \
  --linear-attention-backend fla \
  --attention-backend flash \
  --optimizer adam \
  --lr 1e-5 \
  --min-lr 1e-6 \
  --lr-decay-style cosine \
  --lr-warmup-fraction 0.05 \
  --weight-decay 0.01 \
  --adam-beta1 0.9 \
  --adam-beta2 0.95 \
  --clip-grad 1.0 \
  --use-distributed-optimizer \
  --use-precision-aware-optimizer \
  --main-grads-dtype fp32 \
  --main-params-dtype fp32 \
  --exp-avg-dtype bf16 \
  --exp-avg-sq-dtype bf16 \
  --bf16 \
  --attention-dropout 0.0 \
  --hidden-dropout 0.0 \
  --attention-softmax-in-fp32 \
  --distributed-timeout-minutes 30 \
  --seed "${SEED}" \
  --rollout-seed "${ROLLOUT_SEED}" \
  --no-load-optim \
  --no-load-rng \
  --use-tensorboard \
  --tb-project-name "${RUN_DIR}/tensorboard" \
  --tb-experiment-name "$(basename "${RUN_DIR}")" \
  --train-env-vars '{"CUDA_DEVICE_MAX_CONNECTIONS": "1", "PYTORCH_CUDA_ALLOC_CONF": "max_split_size_mb:1024"}'
