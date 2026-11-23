#!/usr/bin/env bash
# OriGent Online RL (GRPO / GSPO) recipe for Qwen3.6-35B-A3B on Miles + SGLang + Harbor.
#
# Matches the 64-GPU (8x8 H100) synchronous RL recipe with:
#   - Token-In-Token-Out (TITO) session v2 + Rollout Routing Replay (R3)
#   - Joint context-compaction summary supervision (OpenCode 72K reserved / 184K threshold)
#   - Prompt-mean multi-segment loss normalization + dynamic non-zero-std group filtering
#   - Asymmetric length/repetition masking + uniform-logprob NaN-logit guard
#   - Frozen MoE router weights (--freeze-moe-router)
#
# Prerequisites:
#   1. Apply training/rl/patches/miles-origent.patch to radixark/miles@97122c1ed1b7b27a547662057d30ad981128e83e.
#   2. Apply training/rl/patches/harbor-eval-artifacts.patch to harbor-framework/harbor@2ce5ba2af33a00c9fba0463f6403313996373f85
#      and start miles_agent_server.py on worker nodes.
#   3. Set AGENT_SERVER_URLS (comma-separated) or AGENT_SERVER_URLS_BY_NODE (JSON map) for routing.
#   4. Prepare the 2,163-task RL prompt file (train.jsonl) and preloaded OCI images.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
MILES_DIR="${MILES_DIR:?Set MILES_DIR to your patched Miles checkout directory}"
HF_INIT_CKPT="${HF_INIT_CKPT:?Set HF_INIT_CKPT to the SFT HF checkpoint (with frozen visual/MTP keys)}"
SFT_TORCH_DIST_CKPT="${SFT_TORCH_DIST_CKPT:-}"
PROMPT_DATA="${PROMPT_DATA:?Set PROMPT_DATA to the RL 2,163-task train.jsonl}"
RUN_DIR="${RUN_DIR:?Set RUN_DIR to the output RL run directory}"

RESUME="${RESUME:-0}"                         # 0 = fresh start from SFT_TORCH_DIST_CKPT; 1 = resume RUN_DIR/checkpoints
ACTOR_NUM_NODES="${ACTOR_NUM_NODES:-8}"
GPUS_PER_NODE="${GPUS_PER_NODE:-8}"
ROLLOUT_NUM_GPUS="${ROLLOUT_NUM_GPUS:-$((ACTOR_NUM_NODES * GPUS_PER_NODE))}"
SESSION_WORKERS="${SESSION_WORKERS:-64}"
NUM_ROLLOUT="${NUM_ROLLOUT:-100}"
SEED="${SEED:-20260915}"

export CUDA_DEVICE_MAX_CONNECTIONS=1
export AGENT_TRIAL_TIMEOUT="${AGENT_TRIAL_TIMEOUT:-14400}"
export PYTHONPATH="${REPO_ROOT}/training/rl:${PYTHONPATH:-}"
mkdir -p "${RUN_DIR}/checkpoints" "${RUN_DIR}/dump_details" "${RUN_DIR}/tensorboard"

if [[ "${RESUME}" == "1" ]]; then
  LOAD_ARGS=(
    --load "${RUN_DIR}/checkpoints"
    --use-checkpoint-opt-param-scheduler
  )
else
  : "${SFT_TORCH_DIST_CKPT:?Set SFT_TORCH_DIST_CKPT to the SFT Megatron torch_dist checkpoint directory for a fresh start}"
  LOAD_ARGS=(
    --load "${SFT_TORCH_DIST_CKPT}"
    --start-rollout-id 0
    --finetune
    --no-load-optim
    --no-load-rng
  )
fi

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
  --hf-checkpoint "${HF_INIT_CKPT}" \
  "${LOAD_ARGS[@]}" \
  --save "${RUN_DIR}/checkpoints" \
  --save-interval 1 \
  --custom-megatron-post-save-hook-path rl_hooks.retain_latest_ten \
  --prompt-data "${PROMPT_DATA}" \
  --input-key prompt \
  --metadata-key metadata \
  --data-source-path plugins.hwe_rl_coverage.CoverageDataSource \
  --rollout-shuffle \
  --rollout-max-response-len 65536 \
  --rollout-max-context-len 262144 \
  --max-seq-len 262144 \
  --rollout-temperature 1.0 \
  --rollout-top-p 1.0 \
  --rollout-top-k -1 \
  --balance-data \
  --actor-num-nodes "${ACTOR_NUM_NODES}" \
  --actor-num-gpus-per-node "${GPUS_PER_NODE}" \
  --num-gpus-per-node "${GPUS_PER_NODE}" \
  --rollout-num-gpus "${ROLLOUT_NUM_GPUS}" \
  --rollout-num-gpus-per-engine 8 \
  --colocate \
  --offload-train \
  --offload-rollout \
  --tensor-model-parallel-size 2 \
  --pipeline-model-parallel-size 4 \
  --context-parallel-size 4 \
  --sequence-parallel \
  --expert-model-parallel-size 8 \
  --expert-tensor-parallel-size 1 \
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
  --advantage-estimator grpo \
  --disable-grpo-std-normalization \
  --eps-clip 0.2 \
  --eps-clip-high 0.2 \
  --eps-clip-c 3.0 \
  --kl-coef 0.0 \
  --entropy-coef 0.0 \
  --observe-training-entropy \
  --pause-generation-mode abort \
  --optimizer adam \
  --lr 1e-6 \
  --lr-decay-style constant \
  --lr-warmup-fraction 0 \
  --weight-decay 0.01 \
  --adam-beta1 0.9 \
  --adam-beta2 0.999 \
  --clip-grad 1.0 \
  --use-distributed-optimizer \
  --use-precision-aware-optimizer \
  --main-grads-dtype fp32 \
  --main-params-dtype fp32 \
  --optimizer-cpu-offload \
  --overlap-cpu-optimizer-d2h-h2d \
  --optimizer-offload-fraction 1.0 \
  --exp-avg-dtype fp32 \
  --exp-avg-sq-dtype fp32 \
  --bf16 \
  --attention-dropout 0.0 \
  --hidden-dropout 0.0 \
  --attention-softmax-in-fp32 \
  --freeze-moe-router \
  --sglang-server-concurrency 32 \
  --sglang-ep-size 8 \
  --sglang-mem-fraction-static 0.8 \
  --sglang-context-length 262144 \
  --sglang-chunked-prefill-size 8192 \
  --sglang-attention-backend fa3 \
  --sglang-cuda-graph-bs 1 2 4 8 16 24 32 40 \
  --sglang-max-running-requests 40 \
  --sglang-max-mamba-cache-size 256 \
  --sglang-disable-custom-all-reduce \
  --sglang-tool-call-parser qwen3_coder \
  --sglang-reasoning-parser qwen3 \
  --sglang-allow-auto-truncate \
  --sglang-router-port 31000 \
  --session-server-port 30000 \
  --session-server-workers "${SESSION_WORKERS}" \
  --custom-generate-function-path miles.rollout.generate_hub.agentic_tool_call.generate \
  --custom-agent-function-path hwe_agent.run \
  --custom-rm-path rl_hooks.reward_func \
  --dynamic-sampling-filter-path rl_hooks.valid_reward_group \
  --tito-model qwen35 \
  --use-session-server v2 \
  --session-message-matcher loose_tool_call \
  --session-sample-postprocessor-path plugins.tmax_tito.mask_excluded_turns \
  --rollout-function-path distributed_rollout.CheckedDistributedRollout \
  --update-weight-transfer-mode broadcast \
  --update-weight-buffer-size 1073741824 \
  --distributed-timeout-minutes 60 \
  --skip-actor-forward-only \
  --use-rollout-routing-replay \
  --use-routing-replay \
  --pin-rollout-manager-to-head \
  --num-rollout "${NUM_ROLLOUT}" \
  --global-batch-size 512 \
  --num-steps-per-rollout 1 \
  --rollout-batch-size 64 \
  --over-sampling-batch-size 64 \
  --n-samples-per-prompt 8 \
  --rollout-submission-granularity group \
  --seed "${SEED}" \
  --dump-details "${RUN_DIR}/dump_details" \
  --use-tensorboard \
  --tb-project-name "${RUN_DIR}/tensorboard" \
  --tb-experiment-name "$(basename "${RUN_DIR}")" \
  --train-env-vars '{"CUDA_DEVICE_MAX_CONNECTIONS": "1", "PYTORCH_CUDA_ALLOC_CONF": "max_split_size_mb:1024"}'
