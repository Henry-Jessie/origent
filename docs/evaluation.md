# Evaluation Guide

OriGent evaluates hardware engineering agents on **HWE-Bench v1.1** (417 tasks across 6 held-out repositories: `ibex`, `cva6`, `caliptra-rtl`, `rocket-chip`, `XiangShan`, `opentitan`).

Evaluation runners, agent adapters, OpenCode configs, and the daemonless `crun` container backend live under `evaluation/`.

---

## 1. Standard Evaluation Protocol

All Qwen3.6-35B-A3B / OriGent evaluations use **OpenCode `1.18.22`** inside Harbor with identical decoding and compaction parameters:

| Parameter | Value |
| --- | --- |
| Agent Framework | OpenCode `1.18.22` (`evaluation/harbor_preinstalled_opencode.py`) |
| Context Window | `262,144` tokens |
| Max Generated Tokens / Turn | `65,536` tokens |
| Compaction | `auto: true`, `prune: false`, `reserved: 73,728` (triggers at `188,416` tokens) |
| Sampling | `temperature = 1.0`, `top_p = 1.0`, `top_k = -1` |
| Agent / Verifier Budget | **6 hours** agent; verifier **1,800s** default on official HWE-Bench (`4,500s` for the 7 long Rocket/OpenTitan tasks), or **3,600s** on OriGent synthesized Harbor tasks |
| Metric | Resolve rate (% of tasks passing official verifier; empty patches count as failed) |

See [evaluation/configs/opencode_eval.example.json](../evaluation/configs/opencode_eval.example.json) for standalone OpenCode configuration and [evaluation/configs/harbor_agent_profile.example.json](../evaluation/configs/harbor_agent_profile.example.json) for the Harbor agent profile consumed by `evaluation/run_hwe_eval.py`.

---

## 2. Serving OriGent Models with SGLang

Serve any Hugging Face OriGent checkpoint (`OriGent-SFT` or `OriGent-RL`) on 8 × H100 GPUs with TP8/EP8 and the Qwen3 coder tool/reasoning parsers:

```bash
python3 -m sglang.launch_server \
  --model-path /path/to/OriGent-RL-35B-A3B \
  --served-model-name origent-35b-a3b \
  --host 0.0.0.0 \
  --port 8000 \
  --tp-size 8 \
  --ep-size 8 \
  --context-length 262144 \
  --chunked-prefill-size 8192 \
  --mem-fraction-static 0.8 \
  --attention-backend fa3 \
  --tool-call-parser qwen3_coder \
  --reasoning-parser qwen3 \
  --allow-auto-truncate
```

> Make sure the served checkpoint contains the full Qwen3.6-35B-A3B weight set (including frozen visual/MTP keys if exported directly from Megatron; public Hugging Face releases already include them).

---

## 3. Running Evaluations

### A. Official HWE-Bench (`pku-liang/hwe-bench`, 417 Tasks)

Official HWE-Bench separates agent patch extraction (Harbor verifier writes `model_patch.diff` and placeholder `reward=0`) from offline container verification (`evaluator.py`, `1800s` default timeout / `4500s` for the 7 long Rocket/OpenTitan tasks).

To reproduce HWE-Bench v1.1 scores:
1. Clone `https://github.com/pku-liang/hwe-bench` (`v1.1` tag) and follow its rollout + offline scoring workflow.
2. Configure OpenCode `1.18.22` using [evaluation/configs/opencode_eval.example.json](../evaluation/configs/opencode_eval.example.json) pointing to your SGLang server (`http://127.0.0.1:8000/v1`), with a 6-hour agent limit.
3. Run HWE-Bench's official offline `evaluator.py` on the extracted patches to compute the final resolve rate.

### B. Self-Contained OriGent Synthesized Harbor Tasks (`evaluation/run_hwe_eval.py`)

For OriGent's synthesized tasks (where each task's `tests/test.sh` runs `target.sh` and `regression.sh` directly and writes binary `reward.txt` in `{0, 1}`), `evaluation/run_hwe_eval.py` dispatches batches concurrently against patched Harbor agent servers (`harbor-eval-artifacts.patch` applied to `harbor@2ce5ba2af33a00c9fba0463f6403313996373f85`):

Start the Harbor agent server with `HARBOR_TASKS_DIR` pointing at a flat task directory (`<dir>/<instance_id>/`, e.g., exported via `scripts/export_harbor_tasks.py --flat` or a single repository directory `tasks/<repo>`), `HARBOR_TIMEOUT_MULTIPLIER=1.0`, and `HARBOR_DISABLE_DOCKER_PRUNE=1`, then run:

```bash
python3 evaluation/run_hwe_eval.py \
  --prompt-data /path/to/eval_prompts.jsonl \
  --output-dir ./eval_out \
  --model origent-rl \
  --model-urls http://127.0.0.1:8000/v1 \
  --agent-servers-by-node '{"node0": "http://127.0.0.1:18080"}' \
  --agent-config evaluation/configs/harbor_agent_profile.example.json \
  --concurrency 16
```

Each line of `--prompt-data` is a JSON object with `metadata.instance_id`, `metadata.sandbox_node`, and any task metadata passed to `miles_agent_server.py`. Pass `--model-urls-file` (reloaded before each trajectory) or `--model-balancer` (`evaluation/hwe_eval_balancer.py` on Ray) when load-balancing across multiple SGLang servers.

### C. Daemonless `crun` Backend (`evaluation/tmax_runtime/`)

For 20–32+ concurrent sandboxes per node without Docker daemon contention, `evaluation/tmax_runtime/harbor_crun_environment.py` (`CrunHarborEnvironment`) runs tasks directly from our OCI image archive via `umoci` + rootless `crun`:
- Export `PYTHONPATH="/path/to/origent/evaluation:${PYTHONPATH:-}"` (add `/path/to/origent/training/rl/cpu_runtime` as well when using `GuardedCaseEnvironment`).
- Set `HARBOR_ENV_IMPORT_PATH="tmax_runtime.harbor_crun_environment:CrunHarborEnvironment"` (or `guarded_case_runtime:GuardedCaseEnvironment` with memory limits; see [rl-training.md](rl-training.md)).
- Set `ORIGENT_WORK_ROOT` with OpenCode `1.18.22` staged at `sandbox/agent_runtime/opencode-1.18.22/bin/opencode` and `sandbox/agent_runtime/opencode-1.18.22/models.json`.
- Set `ORIGENT_OCI_ROOT` to your local OCI archive directory (supports both root `index.json` archives and `<root>/cache/oci` caches) and `ORIGENT_OCI_LOCAL_ROOT` to fast node-local NVMe for reflinked bundles.
- Set `ORIGENT_OCI_PROXY` if registry pulls require an HTTP proxy.

---

## 4. Benchmark Suites & Reference Results

### HWE-Bench (`pku-liang/hwe-bench`, 417 Tasks)

- **Composition**: 172 open-source simulator tasks (`ibex`: 35, `cva6`: 35, `caliptra-rtl`: 16, `rocket-chip`: 32, `XiangShan`: 54) + 245 `opentitan` tasks.
- Always distinguish **HWE-Bench v1.0** vs. **HWE-Bench v1.1** (`v1.1` fixed benchmark test harness defects and prompt ambiguities; scores are not directly comparable across versions).
- **HWE-Bench v1.1 release-line results**:
  - `Qwen3.6-35B-A3B Base`: `170.0 / 417` (**40.8%**)
  - `OriGent-SFT` (906 SFT updates): `278.7 / 417` (**66.8%**, 3 runs: 272 / 285 / 279)
  - `OriGent-RL` (51 GRPO updates): `309.3 / 417` (**74.2%**, 3 runs: 311 / 312 / 305)

---

## 5. Hardware Evaluation Engineering Notes

If you run large-scale HWE-Bench evaluations on your own cluster, watch for these hardware-specific failure modes:

1. **Patch extraction must preserve binary diffs**: Use `git diff --binary` and handle patch files as raw `bytes` (some hardware test assets and reference patches contain `\r\n` line endings or binary blobs).
2. **Container memory protection**: Hardware simulations (`verilator`, `sbt`, `circt`, `vcs`) can spike above 100 GiB RSS under malformed generated code. Enforce container memory limits (`--memory 64g` / cgroups or `training/rl/cpu_runtime/sandbox_memory_guard.py`) to prevent single tasks from OOM-killing co-located sandboxes.
3. **VCS / OpenTitan license server hardening**: If your OpenTitan evaluation environment shares host networking with a FlexLM license server (`lmgrd`), launch `lmgrd` with `-x lmdown -x lmremove` so agent commands cannot accidentally shut down the shared license daemon. Also verify simulation logs explicitly (e.g., `TEST PASSED CHECKS`) rather than relying solely on `simv` exit code `0`.
4. **Offline / pre-warmed caches**: When running evaluators offline (`no-network`), pre-warm Maven/sbt/Cargo/Bazel caches in your base images so transient upstream rate limits (e.g., Maven Central HTTP 429) do not cause false test failures.
