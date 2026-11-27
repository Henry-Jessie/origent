# Online Reinforcement Learning (GRPO) Guide

OriGent's online RL stage continues from the SFT checkpoint on **2,163 held-out tasks across 23 hardware repositories**, executing real OpenCode agent rollouts inside isolated container sandboxes and updating the policy with **GRPO** via **Miles + SGLang + Harbor**.

All RL runtime hooks, plugins, Miles/Harbor patches, CPU sandbox-guard components, and launch scripts live under `training/rl/`.

---

## 1. Architecture Overview

```text
GPU Cluster (8 x 8 H100, colocated SGLang + Megatron via Miles)
  ├── SGLang Rollout Engines (8 x TP8/EP8, TITO Session Server v2, R3 expert logging)
  ├── Miles Rollout Manager (training/rl/hwe_agent.py, rl_hooks.py, distributed_rollout.py)
  │     └── HTTP dispatch (256 concurrent sandboxes; 64 mixed groups x 8 rollouts = 512 trajectories/update)
  └── Patched Harbor Agent Servers (harbor/miles_agent_server.py + training/rl/cpu_runtime/)
        ├── OpenCode 1.18.22 inside crun / Docker task containers (3h agent / 1h verifier)
        ├── opencode_compaction.mjs (sends x-hwe-opencode compaction provenance headers)
        ├── sandbox_memory_guard.py (per-sandbox & host PSS OOM protection)
        └── Binary verifier reward (/logs/verifier/reward.txt -> {0, 1})
```

Synchronous colocated execution (`--colocate --offload-train --offload-rollout`) avoids policy staleness while dedicating all 64 H100 GPUs to rollout generation and then offloading SGLang to run Megatron training (`TP=2, PP=4, CP=4, DP=2, EP=8`).

---

## 2. Applying OriGent Patches to Miles & Harbor

### Miles (`radixark/miles@97122c1ed1b7b27a547662057d30ad981128e83e`)

Apply the unified OriGent patch (`training/rl/patches/miles-origent.patch`) onto a clean checkout of Miles (with `sgl-project/sglang@aea7fb92c047c9c096eae66460acb25dec9ae5a9` and `fzyzcjy/torch_memory_saver@b5588e83de86412a48689a6583a4b567e75f7acc`):

```bash
git clone https://github.com/radixark/miles.git
cd miles
git checkout 97122c1ed1b7b27a547662057d30ad981128e83e
git apply /path/to/origent/training/rl/patches/miles-origent.patch
```

What `miles-origent.patch` adds (used alongside Miles's built-in `--disable-grpo-std-normalization` flag):
- **`--freeze-moe-router`** (also provided standalone in `training/rl/patches/router-freeze.patch`): sets `.mlp.router.weight.requires_grad = False` before DDP wrapping so MoE router weights remain fixed while Rollout Routing Replay ($R^3$) replays SGLang expert selections.
- **Prompt-mean token loss aggregation**: aggregates `loss_mask` totals across all 8 rollouts (and their compaction segments) of each prompt (`prompt_mask_sums` via `plugins/hwe_prompt_mean.py`), computing each prompt's token mean and averaging uniformly over prompts.
- **Session v2 TITO postprocessor & compaction provenance**: reads the `x-hwe-opencode` header injected by `evaluation/tmax_runtime/opencode_compaction.mjs` and invokes `--session-sample-postprocessor-path`.
- **Bounded-memory chunked SFT cross-entropy** (`sft_ce.py`), **training entropy telemetry** (`--observe-training-entropy`), **R3 int16 routed-expert storage**, and **CPU-offloaded Adam step restoration** (`adam_step.py`).

### Harbor (`harbor-framework/harbor@2ce5ba2af33a00c9fba0463f6403313996373f85`)

Apply `training/rl/patches/harbor-eval-artifacts.patch` to expose `trial_dir`, structured `error` payloads, and per-request sampling parameters on `miles_agent_server.py`:

```bash
git clone https://github.com/harbor-framework/harbor.git
cd harbor
git checkout 2ce5ba2af33a00c9fba0463f6403313996373f85
git apply /path/to/origent/training/rl/patches/harbor-eval-artifacts.patch
```

---

## 3. Core RL Modules & Plugins (`training/rl/`)

| Module | Purpose |
| --- | --- |
| `hwe_agent.py` | Custom Miles `agentic_tool_call` agent dispatching trials to Harbor agent servers via `AGENT_SERVER_URLS` / `AGENT_SERVER_URLS_BY_NODE` and `AGENT_TRIAL_TIMEOUT`. |
| `rl_hooks.py` | Implements `reward_func`, `valid_reward_group` (dynamic non-zero-std filtering, missing-reward rejection, and `uniform_logprob_run` NaN-logit guard), and checkpoint retention (`retain_latest_ten`). |
| `distributed_rollout.py` | `CheckedDistributedRollout` verifying distributed session-server health and $R^3$ settings before rollout collection (`ORIGENT_ROLLOUT_IPS` optional). |
| `plugins/tmax_tito.py` | `mask_excluded_turns` TITO postprocessor combining compaction admission, asymmetric length masking, and repetition masking. |
| `plugins/hwe_compaction.py` | Four-rule compaction-summary admission: (1) native compaction provenance (`x-hwe-opencode`), (2) `finish=stop`, (3) non-empty visible summary, (4) adopted in the subsequent segment's context. |
| `plugins/hwe_prompt_mean.py` | Computes `prompt_mask_sums` across all 8 rollouts and compaction segments of each prompt (`group_index`) for prompt-level token-mean normalization. |
| `plugins/hwe_repetition.py` | Exact n-gram repetition detector (`ngram=300, window=8300, min_len=16384, min_repeat=15`) with asymmetric masking: passing trajectories mask the repeating turn to `0`; failing trajectories retain supervision up to the first repeat boundary. |
| `plugins/hwe_rl_coverage.py` | `CoverageDataSource`: pure random epoch shuffling across the 2,163 RL tasks and full pre-filter group telemetry (`prompt-coverage.jsonl`). |

### Filtering & Asymmetric Masking Rules

1. **Dynamic Group Filtering**: Complete 8-rollout groups with `0/8` or `8/8` passes are dropped and resampled; only mixed-outcome groups (`1..7` passes) enter the update.
2. **Length-Limit Asymmetry**: Truncated generations (`finish=length`) are masked to `0` on **passing** trajectories, while **failing** trajectories keep supervision.
3. **Timeout Preservation**: Tasks that time out during agent execution but still produce a valid patch passing verification (`reward=1`) are retained normally.
4. **NaN-Logit Uniform-Sampling Guard**: `rl_hooks.valid_reward_group` drops any group containing a run of $\ge 64$ consecutive sampled tokens whose log-probability lies within $\pm 0.002$ of $-\ln|\mathcal{V}|$ ($|\mathcal{V}| = 248{,}320$).

---

## 4. Starting Patched Harbor Agent Servers

On each CPU / rollout node, launch `miles_agent_server.py` from your patched Harbor checkout with `training/rl/cpu_runtime` and `evaluation` on `PYTHONPATH`:

```bash
export PYTHONPATH="/path/to/origent/training/rl/cpu_runtime:/path/to/origent/evaluation:${PYTHONPATH:-}"
export HARBOR_TASKS_DIR="/path/to/OriGent-RL-Data/tasks" # flat directory containing <instance_id>/
export HARBOR_TIMEOUT_MULTIPLIER=1.0                  # keep 10800s = 3h agent, 3600s = 1h verifier
export HARBOR_VERIFIER_TIMEOUT_SEC=3600
export HARBOR_DISABLE_DOCKER_PRUNE=1                  # prevent pruning restored local images in Docker mode

# For crun + PSS memory guard (requires host container-namespace privileges; omit to use Docker backend):
# Note: released OriGent-RL-Data task.toml files set network_mode = "no-network" (which enables an
# offline seccomp socket filter in crun_backend.py); when running OpenCode inside crun containers
# against an external SGLang HTTP endpoint, change network_mode to allow host/cluster SGLang traffic.
# Stage OpenCode 1.18.22 beforehand at:
#   $ORIGENT_WORK_ROOT/sandbox/agent_runtime/opencode-1.18.22/bin/opencode
#   $ORIGENT_WORK_ROOT/sandbox/agent_runtime/opencode-1.18.22/models.json
mkdir -p /tmp/origent-oci-local && echo 4 > /tmp/origent-oci-local/unpack-limit
export HARBOR_ENV_IMPORT_PATH="guarded_case_runtime:GuardedCaseEnvironment"
export ORIGENT_WORK_ROOT="/path/to/origent-work-root"
export ORIGENT_OCI_ROOT="/path/to/OriGent-RL-Data/images"
export ORIGENT_OCI_LOCAL_ROOT="/tmp/origent-oci-local"
export HWE_PROFILE_TEMPLATE_ROOT="/tmp/origent-oci-local/templates"
export HWE_UNPACK_LIMIT_FILE="/tmp/origent-oci-local/unpack-limit"  # concurrency 1..8
export HWE_RESOURCE_GUARD_MARKER="/tmp/origent-oci-local/guard.json"
export HWE_SANDBOX_MEMORY_BYTES=$((128 * 1024 * 1024 * 1024))

python3 /path/to/patched-harbor/miles_agent_server.py \
  --host 0.0.0.0 \
  --port 18080 \
  --max-concurrent 32 \
  --agent-timeout 10800
```

- `evaluation/tmax_runtime/harbor_crun_environment.py` automatically installs `evaluation/tmax_runtime/opencode_compaction.mjs` into `/opt/opencode/hwe_compaction.mjs`; include `"plugin": ["file:///opt/opencode/hwe_compaction.mjs"]` in `opencode_config` (see [evaluation/configs/harbor_agent_profile.example.json](../evaluation/configs/harbor_agent_profile.example.json)) so OpenCode emits `x-hwe-opencode` provenance headers for joint compaction supervision.
- `training/rl/cpu_runtime/guarded_case_runtime.py` and `sandbox_memory_guard.py` monitor container PSS memory and host memory pressure to terminate runaway compiler/simulator builds before host OOM kills (`test_guard.py` provides unit tests).

---

## 5. Launching Online GRPO Training

Before running `ray start` on cluster nodes, ensure `PYTHONPATH=/path/to/origent/training/rl`, `AGENT_SERVER_URLS` (required for the public `OriGent-RL-Data/train.jsonl`, which omits internal `sandbox_node` tags; add `AGENT_SERVER_URLS_BY_NODE` only if custom prompts pin `metadata.sandbox_node`), and `AGENT_TRIAL_TIMEOUT=14400` are present in the Ray worker environment (trainer workers receive `CUDA_DEVICE_MAX_CONNECTIONS=1` automatically via `--train-env-vars`). Once the Ray cluster (8 × 8 H100 GPUs) and Harbor agent servers are running:

```bash
export MILES_DIR=/path/to/patched-miles
export HF_INIT_CKPT=/path/to/origent-sft-hf            # SFT HF checkpoint (with 352 frozen visual/MTP keys)
export SFT_TORCH_DIST_CKPT=/path/to/origent-sft-dcp    # SFT Megatron torch_dist checkpoint (for fresh start)
export PROMPT_DATA=/path/to/OriGent-RL-Data/train.jsonl
export RUN_DIR=/path/to/runs/origent-rl-grpo
export NUM_ROLLOUT=51                                  # OriGent-RL is the checkpoint after 51 GRPO updates (recipe default is 100)

# Route rollouts across Harbor agent servers (use AGENT_SERVER_URLS_BY_NODE JSON map if prompts pin sandbox_node)
export AGENT_SERVER_URLS="http://node0:18080,http://node1:18080"
export AGENT_TRIAL_TIMEOUT=14400                       # 4h HTTP backstop covering 3h agent + 1h verifier

# Fresh start from SFT checkpoint (set RESUME=1 to resume from RUN_DIR/checkpoints)
bash training/rl/recipes/train_rl_grpo_qwen36_35ba3b.sh
```

> **Checkpoint count & retention:** `OriGent-RL` corresponds to **51 completed GRPO updates** (Miles uses 0-indexed `rollout_id = 0..50`, so this checkpoint is saved as `checkpoints/iter_0000050`). Because the launch script defaults to `NUM_ROLLOUT=100` and enables `rl_hooks.retain_latest_ten`, set `NUM_ROLLOUT=51` if you want to stop and retain the 51-update checkpoint (otherwise it will be pruned once step 61 completes).

### GRPO Hyperparameters (`train_rl_grpo_qwen36_35ba3b.sh`)

| Setting | Value |
| --- | --- |
| Advantage Estimator | `grpo` (`--disable-grpo-std-normalization`), prompt-mean token loss |
| Group Batch / Rollouts | `64 groups × 8` (`GBS = 512`, `1 update/rollout`, `256` concurrent sandboxes) |
| Clipping | `eps_clip = 0.2`, `eps_clip_high = 0.2`, `eps_clip_c = 3.0` |
| Router Freezing | Enabled (`--freeze-moe-router`) |
| Optimizer & Schedule | Constant LR `1e-6`, Adam (`β1=0.9, β2=0.999`, `wd=0.01`, `clip_grad=1.0`, CPU-offloaded FP32 states), `kl=0`, `entropy=0` |
| Context / Output / Compaction | `262,144` / `65,536` / `reserved=73,728` (184K trigger, `prune=false`) |
| Sampling & Consistency | `T=1.0, top_p=1.0, top_k=-1`, TITO + $R^3$ (`--use-rollout-routing-replay --use-routing-replay`) |

### Monitoring True Pass Rate During Training

Because Miles's built-in `rollout/episode_raw_reward` logs only post-filter mixed groups, monitor true pre-filter solve rate and `pass@k` from `<RUN_DIR>/checkpoints/rollout/prompt-coverage.jsonl` written by `plugins/hwe_rl_coverage.py`.
