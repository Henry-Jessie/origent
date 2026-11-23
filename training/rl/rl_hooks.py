"""Compose native group filters and retain only this RL run's latest checkpoints."""
import json
import math
from pathlib import Path
import re
import shutil

# When SGLang sanitizes NaN logits it samples uniformly until max_new_tokens, so every token of the
# tail has rollout logprob -ln V. Rollouts 39, 43 and 50 trained on such tails and their steps spiked
# (11-16); a group with such a run is dropped and refilled like other filtered groups.
UNIFORM_RUN_TOKENS = 64
UNIFORM_TOLERANCE = 2e-3


async def reward_func(args, samples, **kwargs):
    if isinstance(samples, list):
        return [sample.metadata.get("reward", 0.0) for sample in samples]
    return samples.metadata.get("reward", 0.0)


def longest_uniform_run(sample, vocab_size):
    target = -math.log(vocab_size)
    best = run = 0
    for logprob in sample.rollout_log_probs:
        run = run + 1 if abs(logprob - target) < UNIFORM_TOLERANCE else 0
        best = max(best, run)
    return best


def valid_reward_group(args, samples, **kwargs):
    # Miles applies aborted/missing-native-reward filters before this callback.
    from miles.rollout.filter_hub.base_types import FilterOutput, iter_samples
    from miles.rollout.filter_hub.common_filters import apply_reward_nonzero_std_filter

    runs = {s.index: n for s in iter_samples(samples)
            if (n := longest_uniform_run(s, args.vocab_size)) >= UNIFORM_RUN_TOKENS}
    if runs:
        group_index = next(iter_samples(samples)).group_index
        print(json.dumps({"uniform_logprob_run": {"group_index": group_index, "runs": runs}}), flush=True)
        return FilterOutput(keep=False, reason="uniform_logprob_run")
    if any(s.metadata.get("eval_report", {}).get("reward") is None
           for s in iter_samples(samples)):
        return FilterOutput(keep=False, reason="missing_verifier_reward")
    return apply_reward_nonzero_std_filter(args, samples, **kwargs)


def retain_latest_ten(args, rollout_id, checkpoint_dir, hf_checkpoint_dir):
    root = Path(args.save)
    current = Path(checkpoint_dir)
    assert current == root / f"iter_{rollout_id:07d}"
    assert int((root / "latest_checkpointed_iteration.txt").read_text()) == rollout_id
    assert (current / ".metadata").is_file()
    checkpoints = sorted((int(p.name[5:]), p) for p in root.iterdir()
                         if re.fullmatch(r"iter_\d{7}", p.name)
                         and p.is_dir() and not p.is_symlink()
                         and int(p.name[5:]) <= rollout_id)
    removed = []
    for step, checkpoint in checkpoints[:-10]:
        if hf_checkpoint_dir is not None:
            old_hf = Path(args.save_hf.format(rollout_id=step))
            assert old_hf.parent == Path(hf_checkpoint_dir).parent and not old_hf.is_symlink()
            if old_hf.exists():
                shutil.rmtree(old_hf)
        (root / "rollout" / f"global_dataset_state_dict_{step}.pt").unlink(missing_ok=True)
        shutil.rmtree(checkpoint)
        removed.append(step)
    print(json.dumps({"checkpoint_retention": {"saved": rollout_id,
        "kept": [step for step, _ in checkpoints[-10:]], "removed": removed}}), flush=True)
