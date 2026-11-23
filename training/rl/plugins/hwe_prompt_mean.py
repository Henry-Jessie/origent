"""Token means within a prompt, averaged over prompts rather than trajectories."""
from collections import defaultdict


def prompt_mask_sums(samples, loss_masks, samples_per_prompt):
    totals = defaultdict(int)
    trajectories = defaultdict(set)
    for sample, mask in zip(samples, loss_masks, strict=True):
        assert sample.group_index is not None
        totals[sample.group_index] += sum(mask)
        # Same key as train_data_conversion: single-segment samples keep rollout_id None.
        trajectories[sample.group_index].add(sample.rollout_id if sample.rollout_id is not None else sample.index)
    assert all(len(ids) == samples_per_prompt for ids in trajectories.values())
    return [totals[sample.group_index] for sample in samples]


def prompt_reducer(reducer, samples_per_prompt):
    # Miles later divides by the number of original trajectories (B * G).
    # Multiplying by G here leaves 1/B times each prompt's token mean.
    def reduce(values):
        return reducer(values) * samples_per_prompt
    return reduce
