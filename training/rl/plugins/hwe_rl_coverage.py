"""Track prompt coverage; each epoch takes every prompt once in a fresh random order."""

from collections import Counter
import json
from pathlib import Path
import random

from miles.rollout.data_source import RolloutDataSource


class CoverageDataSource(RolloutDataSource):
    def __init__(self, args):
        if not args.rollout_global_dataset or args.partial_rollout:
            raise ValueError("HWE coverage requires a global dataset and synchronous, non-partial rollout")
        if args.rollout_submission_granularity not in (None, "group"):
            raise ValueError("HWE coverage requires group submission")
        super().__init__(args)
        self.prompts = {s.metadata["instance_id"]: s for s in self.dataset.origin_samples}
        if not self.prompts or len(self.prompts) != len(self.dataset.origin_samples):
            raise ValueError("HWE prompt data must be nonempty and have unique instance IDs")
        self.metadata["coverage"] = {"epochs": [{}], "order": self._order()}
        self.inflight = {}

    def _order(self):
        return [s.metadata["instance_id"] for s in self.dataset.samples]

    def begin_rollout(self, rollout_id):
        self.rollout_id = rollout_id

    def get_samples(self, num_samples):
        epochs = self.metadata["coverage"]["epochs"]
        groups = []
        while len(groups) < num_samples:
            if self.sample_offset == len(self.dataset):
                # Prompts missed in the previous epoch are not prioritized in the next epoch:
                # they are mostly long tasks and would fill several whole rollouts. Pending results never block sampling.
                self.epoch_id += 1
                order = list(self.prompts)
                random.Random(self.args.rollout_seed + self.epoch_id).shuffle(order)
                self.dataset.samples = [self.prompts[case_id] for case_id in order]
                self.dataset.epoch_id = self.epoch_id
                self.sample_offset = 0
                epochs.append({})

            batch = super().get_samples(min(num_samples - len(groups), len(self.dataset) - self.sample_offset))
            for group in batch:
                sample = group[0]
                case_id = sample.metadata["instance_id"]
                row = {"epoch": self.epoch_id, "group_index": sample.group_index,
                       "rollout_id": self.rollout_id, "outcome": "pending",
                       "rewards": None, "trained": False}
                epochs[-1][case_id] = row
                self.inflight[sample.group_index] = row
            groups.extend(batch)
        return groups

    def record_result(self, group_index, outcome, rewards):
        row = self.inflight.pop(group_index)
        row.update(outcome=outcome, rewards=rewards)

    def finish_rollout(self):
        for group_index in list(self.inflight):
            self.record_result(group_index, "cancelled", None)
        self.write_reports()

    def add_samples(self, samples):
        assert not samples, "HWE coverage regenerates prompts; partial trajectories cannot be recycled"

    def save(self, rollout_id):
        # Miles calls this after the optimizer update and model checkpoint succeed.
        assert not self.inflight
        for epoch in self.metadata["coverage"]["epochs"]:
            for row in epoch.values():
                if row["outcome"] == "selected" and row["rollout_id"] <= rollout_id:
                    row["trained"] = True
        self.metadata["coverage"]["order"] = self._order()
        super().save(rollout_id)
        self.write_reports()

    def load(self, rollout_id=None):
        super().load(rollout_id)
        self.inflight.clear()
        order = self.metadata["coverage"]["order"]
        if set(order) != set(self.prompts):
            raise ValueError("Coverage checkpoint and prompt dataset have different instance IDs")
        self.dataset.samples = [self.prompts[case_id] for case_id in order]
        self.write_reports()

    def write_reports(self):
        root = Path(self.args.save) / "rollout"
        root.mkdir(parents=True, exist_ok=True)
        epochs = self.metadata["coverage"]["epochs"]
        with (root / "prompt-coverage.jsonl").open("w") as stream:
            for case_id in self.prompts:
                records = [epoch[case_id] for epoch in epochs if case_id in epoch]
                row = {"instance_id": case_id, "sampled_groups": len(records),
                       "trained_groups": sum(r["trained"] for r in records),
                       "outcomes": dict(Counter(r["outcome"] for r in records)), "epochs": records}
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        summaries = []
        for epoch_id, epoch in enumerate(epochs):
            summaries.append({"epoch": epoch_id, "sampled_cases": len(epoch),
                              "trained_cases": sum(r["trained"] for r in epoch.values()),
                              "sampling_complete": len(epoch) == len(self.prompts)
                              and all(r["outcome"] != "pending" for r in epoch.values()),
                              "outcomes": dict(Counter(r["outcome"] for r in epoch.values()))})
        (root / "epoch-coverage.json").write_text(json.dumps(summaries, indent=2) + "\n")
