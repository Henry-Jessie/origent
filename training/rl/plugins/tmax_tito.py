"""TITO sample post-processing for TMax agent trajectories."""

from miles.rollout.session.v2.postprocessor_hub import default_postprocess
from miles.rollout.session.v2.picker_hub.drop_retries import drop_retries
from miles.utils.types import Sample
from plugins.hwe_compaction import admitted_compaction_nodes
from plugins.hwe_repetition import repetition_first_hit


def mask_excluded_turns(
    leaf_samples: list[Sample], session_metadata: dict
) -> list[Sample]:
    """Mask bad successful turns; retain failed turns up to repetition detection."""
    samples = default_postprocess(leaf_samples, session_metadata)
    nodes = {node["id"]: node for node in session_metadata["tree"]["nodes"]}
    admitted = admitted_compaction_nodes(list(nodes.values()))
    repetition_hits = {}

    for sample in samples:
        compactions = [nodes[node_id] for node_id in sample.metadata["leaf"]["path_node_ids"]
                       if nodes[node_id].get("opencode")
                       and nodes[node_id]["opencode"]["agent"] == "compaction"]
        if compactions:
            sample.metadata["hwe_compaction_admission"] = [
                dict(node_id=node["id"], message_id=node["opencode"]["message_id"],
                     response_id=node["response_id"], finish_reason=node["finish_reason"],
                     admitted=node["id"] in admitted)
                for node in compactions
            ]
        response_start = len(sample.tokens) - sample.response_length
        masked_truncated_turns = 0
        masked_truncated_tokens = 0
        masked_compaction_turns = 0
        masked_compaction_tokens = 0
        masked_repetition_turns = 0
        masked_repetition_tokens = 0
        for node_id in sample.metadata["leaf"]["path_node_ids"]:
            node = nodes[node_id]
            mask_truncated = node["truncated"] and sample.reward == 1.0
            mask_compaction = not node["has_tools"] and node_id not in admitted
            completion_start, completion_end = node["completion_span"]
            mask_start = max(completion_start - response_start, 0)
            mask_end = min(completion_end - response_start, sample.response_length)
            if mask_end <= mask_start:
                continue
            # Shared nodes occur in multiple leaves; shortened leaves need their own scan.
            key = (node_id, min(completion_end, len(sample.tokens)))
            if key not in repetition_hits:
                repetition_hits[key] = repetition_first_hit(sample.tokens[completion_start:completion_end])
            hit = repetition_hits[key]
            # Missing rewards are rejected by the existing group filter, not treated as failures.
            mask_repetition = hit >= 0 and sample.reward in (0.0, 1.0) and not mask_compaction
            if not mask_truncated and not mask_compaction and not mask_repetition:
                continue
            if mask_repetition and sample.reward == 0.0:
                # `hit` is exclusive: retain the complete n-gram that first triggers detection.
                mask_start = max(mask_start, completion_start + hit - response_start)
            trainable_tokens = sum(sample.loss_mask[mask_start:mask_end])
            if mask_truncated:
                masked_truncated_turns += 1
                masked_truncated_tokens += trainable_tokens
            if mask_compaction:
                masked_compaction_turns += 1
                masked_compaction_tokens += trainable_tokens
            if mask_repetition and trainable_tokens:
                masked_repetition_turns += 1
                masked_repetition_tokens += trainable_tokens
            sample.loss_mask[mask_start:mask_end] = [0] * (mask_end - mask_start)

        if masked_truncated_turns:
            sample.metadata["tmax_tito_masked_truncated_turns"] = masked_truncated_turns
            sample.metadata["tmax_tito_masked_truncated_tokens"] = (
                masked_truncated_tokens
            )
        if masked_compaction_turns:
            sample.metadata["tmax_tito_masked_compaction_turns"] = (
                masked_compaction_turns
            )
            sample.metadata["tmax_tito_masked_compaction_tokens"] = (
                masked_compaction_tokens
            )
        if masked_repetition_turns:
            sample.metadata["tmax_tito_masked_repetition_turns"] = masked_repetition_turns
            sample.metadata["tmax_tito_masked_repetition_tokens"] = masked_repetition_tokens

    return samples


def drop_compaction_leaves(
    leaf_samples: list[Sample], session_metadata: dict
) -> list[Sample]:
    """Drop standalone OpenCode compaction leaves after retry selection."""
    samples = drop_retries(leaf_samples, session_metadata)
    nodes = {node["id"]: node for node in session_metadata["tree"]["nodes"]}
    return [
        sample
        for sample in samples
        if any(
            nodes[node_id]["has_tools"]
            for node_id in sample.metadata["leaf"]["path_node_ids"]
        )
    ]
