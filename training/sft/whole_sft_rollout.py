"""Read the existing canonical SFT view through the current Miles data source."""
from pathlib import Path

import numpy as np

from hwe_native_sft_tokens import materialize_single_sequence
from miles.rollout.base_types import BaseRolloutFn, RolloutFnTrainOutput
from miles.utils.types import Sample


class WholeSFTRollout(BaseRolloutFn):
    def __init__(self, input):
        super().__init__(input)
        self.tokens = np.memmap(Path(input.args.prompt_data).parent / 'canonical-tokens.u32',
                                dtype='<u4', mode='r')

    def __call__(self, input):
        args = self.constructor_input.args
        groups = self.constructor_input.data_source.get_samples(args.rollout_batch_size)
        count = total = supervised = 0
        for group in groups:
            (sample,) = group
            item = sample.metadata
            assert not item['split_indices']
            offset = item['token_offset']
            canonical = self.tokens[offset:offset + item['canonical_length']].tolist()
            ids, mask = materialize_single_sequence(canonical, item['supervised_ranges'], [])
            first = mask.index(1)
            sample.tokens = ids
            sample.response_length = len(ids) - first
            sample.loss_mask = mask[first:]
            sample.reward = 0.0
            sample.status = Sample.Status.COMPLETED
            count += 1
            total += len(ids)
            supervised += sum(mask)
        print(f'HWE_MOE_SFT rollout={input.rollout_id} samples={count} tokens={total} '
              f'supervised_tokens={supervised}', flush=True)
        return RolloutFnTrainOutput(samples=groups, metrics={
            'sft/input_tokens': total, 'sft/supervised_tokens': supervised,
        })
