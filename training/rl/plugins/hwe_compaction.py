"""Admit only complete OpenCode summaries used by a later build request."""


def admitted_compaction_nodes(nodes: list[dict]) -> set[int]:
    latest = {}
    used = set()
    for node in nodes:  # Miles exports nodes in commit order.
        provenance = node.get("opencode")
        if not provenance:
            continue  # Old or non-OpenCode requests have no summary provenance.
        if provenance["agent"] == "compaction":
            latest[provenance["message_id"]] = node
        elif provenance["agent"] == "build":
            for message_id in provenance["context_summary_ids"]:
                summary = latest.get(message_id)
                if summary is not None:
                    used.add(summary["id"])
    return {
        node["id"]
        for node in nodes
        if node["id"] in used
        and node["request_ok"]
        and node["finish_reason"] == "stop"
        and node["has_content"]
    }
