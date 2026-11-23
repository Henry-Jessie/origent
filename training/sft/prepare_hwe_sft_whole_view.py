"""Keep the previous sample order and mask empty or over-limit reasoning turns."""
import argparse
from collections import Counter
from pathlib import Path
import json
import hashlib

MAX_REASONING_TOKENS = 32768


def mask_reasoning_turns(row, ranges, tokenizer, max_tokens=MAX_REASONING_TOKENS):
    selected = [(i, m) for i, m in enumerate(row['messages'])
                if m['role'] == 'assistant' and m.get('step_loss_mask') == 1]
    if len(selected) != len(ranges):
        raise ValueError(f"Message/range mismatch: {row['metadata']['segment_id']}")
    texts = [(m.get('reasoning_content') or '').strip() for _, m in selected]
    encoded = tokenizer.encode_batch(texts, add_special_tokens=False)
    kept, decisions = [], []
    for (index, message), span, encoding in zip(selected, ranges, encoded, strict=True):
        length = len(encoding.ids)
        reason = ('empty_reasoning' if length == 0 else
                  f'reasoning_gt_{max_tokens}' if length > max_tokens else None)
        if reason:
            message['step_loss_mask'] = 0
        else:
            kept.append(span)
        decisions.append((index, length, reason, span))
    return kept, decisions


def main():
    import numpy as np
    from tokenizers import Tokenizer

    p = argparse.ArgumentParser()
    p.add_argument('--source-dir', type=Path, required=True)
    p.add_argument('--previous-data', type=Path, required=True)
    p.add_argument('--tokenizer', type=Path, required=True)
    p.add_argument('--output-dir', type=Path, required=True)
    p.add_argument('--batch-size', type=int, default=32)
    p.add_argument('--max-reasoning-tokens', type=int, default=MAX_REASONING_TOKENS)
    p.add_argument('--epochs', type=int, default=1)
    a = p.parse_args()
    long_reason = f'reasoning_gt_{a.max_reasoning_tokens}'
    previous = [json.loads(line) for line in a.previous_data.open()]
    previous_by_id = {r['metadata']['segment_id']: r for r in previous}
    if len(previous_by_id) != len(previous) or len(previous) % a.batch_size:
        raise ValueError('Previous view must have unique segments and complete batches')
    tokenizer = Tokenizer.from_file(str(a.tokenizer / 'tokenizer.json'))
    think = tokenizer.token_to_id('<think>')
    end_token = tokenizer.token_to_id('<|im_end|>')
    newline = tokenizer.encode('\n', add_special_tokens=False).ids
    token_file = (a.source_dir / 'canonical-tokens.u32').resolve()
    token_data = np.memmap(token_file, dtype='<u4', mode='r')
    a.output_dir.mkdir(parents=True, exist_ok=False)
    new_rows, order, masked_turns, masked_tokens, long_turns = {}, [], Counter(), Counter(), []
    all_masked = []
    with (a.output_dir / 'miles.jsonl').open('w') as messages_out:
        for line in (a.source_dir / 'miles.jsonl').open():
            row = json.loads(line)
            sid = row['metadata']['segment_id']
            if sid not in previous_by_id:
                continue
            old = previous_by_id[sid]
            item = old['metadata']
            ranges, decisions = mask_reasoning_turns(row, item['supervised_ranges'], tokenizer,
                                                     a.max_reasoning_tokens)
            if not ranges:
                all_masked.append(sid)
                continue
            start = item['token_offset']
            ids = token_data[start:start + item['canonical_length']]
            for begin, end in ranges:
                if (ids[begin - 2:begin].tolist() != [think, *newline]
                        or ids[end - 2:end].tolist() != [end_token, *newline]):
                    raise ValueError(f'Unexpected supervised boundary: {sid}, {begin}:{end}')
            for index, length, reason, (begin, end) in decisions:
                if reason:
                    masked_turns[reason] += 1
                    masked_tokens[reason] += end - begin
                if reason == long_reason:
                    long_turns.append({'segment_id': sid, 'message_index': index,
                                       'reasoning_tokens': length, 'whole_turn_tokens': end - begin})
            new_rows[sid] = {'input': old['input'], 'metadata': {
                **item, 'tokens': item['canonical_length'],
                'supervised_ranges': ranges, 'split_indices': [],
            }}
            order.append(sid)
            messages_out.write(json.dumps(row, ensure_ascii=False) + '\n')
            if len(order) % 250 == 0:
                print(json.dumps({'processed_segments': len(order), 'masked_turns': masked_turns}), flush=True)
    # train.jsonl keeps the previous (shuffled) view order; the source file order only
    # decides the audit copy miles.jsonl written above.
    expected_order = [r['metadata']['segment_id'] for r in previous if r['metadata']['segment_id'] not in all_masked]
    if set(order) != set(expected_order):
        raise ValueError('Source messages do not match the previous training view')
    complete = len(expected_order) // a.batch_size * a.batch_size
    kept = [new_rows[sid] for sid in expected_order[:complete]]
    with (a.output_dir / 'unused-batch-tail.jsonl').open('w') as stream:
        for sid in expected_order[complete:]:
            stream.write(json.dumps(new_rows[sid], ensure_ascii=False) + '\n')
    (a.output_dir / 'all-masked-segments.json').write_text(json.dumps(all_masked, indent=2) + '\n')
    with (a.output_dir / 'train.jsonl').open('w') as stream:
        for row in kept:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    (a.output_dir / 'canonical-tokens.u32').symlink_to(token_file)
    (a.output_dir / 'masked-long-turns.json').write_text(json.dumps(long_turns, indent=2) + '\n')
    summary = {
        'source_rows': len(previous), 'train_rows': len(kept),
        'all_masked_segments': len(all_masked), 'unused_batch_tail': len(expected_order) - complete,
        'train_cases': len({r['metadata']['segment_id'].split('::')[0] for r in kept}),
        'global_batch_size': a.batch_size, 'num_rollout': len(kept)//a.batch_size*a.epochs, 'epochs': a.epochs,
        'steps_per_epoch': len(kept)//a.batch_size,
        'tokens': sum(r['metadata']['tokens'] for r in kept),
        'supervised_tokens': sum(e-s for r in kept for s,e in r['metadata']['supervised_ranges']),
        'supervised_turns': sum(len(r['metadata']['supervised_ranges']) for r in kept),
        'boundary_splits': 0,
        'max_tokens': max(r['metadata']['tokens'] for r in kept),
        'masked_turns': dict(masked_turns), 'masked_tokens': dict(masked_tokens),
        'input_tokens_before': sum(r['metadata']['tokens'] for r in previous),
        'supervised_tokens_before': sum(e-s for r in previous for s,e in r['metadata']['supervised_ranges']),
        'mask_rule': {'field': 'reasoning_content', 'strip': True, 'tokenizer': str(a.tokenizer),
                      'add_special_tokens': False, 'min_inclusive': 1,
                      'max_inclusive': a.max_reasoning_tokens, 'scope': 'whole_assistant_turn'},
        'train_sha256': hashlib.sha256((a.output_dir/'train.jsonl').read_bytes()).hexdigest(),
        'previous_manifest': str(a.previous_data),
        'previous_manifest_sha256': hashlib.sha256(a.previous_data.read_bytes()).hexdigest(),
        'representation': f'whole_trajectory_canonical_reasoning_1_to_{a.max_reasoning_tokens}',
        'source_dir': str(a.source_dir),
    }
    (a.output_dir/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    main()
