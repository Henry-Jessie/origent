"""Independently check source preservation, 8K masks, summary targets and final token index."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
import hashlib
from itertools import islice
import json


def batched(iterable, n):
    it = iter(iterable)
    while batch := tuple(islice(it, n)):
        yield batch
import os
from pathlib import Path

from build_opencode_db_miles_sft import digest
from export_hwe_model_independent_trajectories import read_opencode_session
from hwe_native_sft_tokens import render_row


def initialize(output, source, canonical, tokenizer):
    import numpy as np
    from transformers import AutoTokenizer
    global DATA, OLD_DATA, OLD_INDEX, ENTRIES, TOKENIZER
    DATA = np.memmap(Path(output) / 'canonical-tokens.u32', dtype='<u4', mode='r')
    OLD_DATA = np.memmap(Path(canonical) / 'canonical-tokens.u32', dtype='<u4', mode='r')
    OLD_INDEX = {x['segment_id']: x for x in
                 (json.loads(line) for line in (Path(canonical) / 'token-index.jsonl').open())}
    ENTRIES = {e['case_id']: e for e in
               (json.loads(line) for line in (Path(source) / 'manifest/accepted.jsonl').open())}
    TOKENIZER = AutoTokenizer.from_pretrained(tokenizer, local_files_only=True)


def verify_row(task):
    row, item = task
    sid = item['segment_id']
    assert row['metadata']['segment_id'] == sid
    start, length = item['token_offset'], item['canonical_length']
    ids = DATA[start:start + length]
    assert len(ids) == length == item['tokens'] <= 262144
    assert hashlib.sha256(ids.tobytes()).hexdigest() == item['canonical_sha256']
    spans = item['supervised_ranges']
    assert spans and not item['split_indices']
    cursor = 0
    for begin, end in spans:
        assert cursor <= begin < end <= length, sid
        assert ids[begin-2:begin].tolist() == [TOKENIZER.convert_tokens_to_ids('<think>'), 198], sid
        assert ids[end-2:end].tolist() == [TOKENIZER.convert_tokens_to_ids('<|im_end|>'), 198], sid
        cursor = end
    entry = ENTRIES[item['instance_id']]
    assert item['repo'] == entry['repo']
    if item['sample_kind'] == 'build':
        old = next(json.loads(line) for line in Path(entry['miles_cases_path']).open()
                   if json.loads(line)['metadata']['segment_id'] == sid)
        selected = [(i, m) for i, m in enumerate(old['messages'])
                    if m['role'] == 'assistant' and m['step_loss_mask'] == 1]
        lengths = [len(x) for x in TOKENIZER(
            [(m.get('reasoning_content') or '').strip() for _, m in selected],
            add_special_tokens=False, return_attention_mask=False)['input_ids']]
        expected = []
        old_item = OLD_INDEX[sid]
        for (index, message), n, span in zip(selected, lengths, old_item['supervised_ranges'], strict=True):
            old['messages'][index]['step_loss_mask'] = int(1 <= n <= 8192)
            if 1 <= n <= 8192:
                expected.append(span)
        assert row['messages'] == old['messages'] and row['tools'] == old['tools'], sid
        assert spans == expected, sid
        offset = old_item['token_offset']
        assert length == old_item['canonical_length']
        assert (ids == OLD_DATA[offset:offset+length]).all(), sid
    else:
        assert item['sample_kind'] == 'compaction' and row['tools'] == []
        assert len(row['messages']) == 3
        assert [m['role'] for m in row['messages']] == ['system', 'user', 'assistant']
        assert [m['step_loss_mask'] for m in row['messages']] == [0, 0, 1]
        _, order, raw, parts = read_opencode_session(Path(entry['database']))
        mid = row['metadata']['summary_message_id']
        msg = raw[mid]
        assert msg['agent'] == 'compaction' and msg['finish'] == 'stop' and msg['summary'] is True
        content = '\n\n'.join(p['text'].strip() for p in parts[mid] if p['type'] == 'text' and p['text'].strip())
        reasoning = '\n\n'.join(p['text'] for p in parts[mid] if p['type'] == 'reasoning' and p['text'])
        response = row['messages'][-1]
        assert response['content'] == content and response['reasoning_content'] == reasoning
        assert 1 <= len(TOKENIZER.encode(reasoning.strip(), add_special_tokens=False)) <= 8192
        assert row['metadata']['request_sha256'] == digest({
            'system': row['messages'][0]['content'], 'user': row['messages'][1]['content']})
        assert all(order.index(key) < order.index(msg['parentID']) for key in row['metadata']['history_message_ids'])
        rendered = render_row(TOKENIZER, row)
        assert rendered['ids'] == ids.tolist(), sid
        assert spans == [[t['start'], t['end']] for t in rendered['targets']]
        assert all(t['split'] is None for t in rendered['targets'])
    return {'kind': item['sample_kind'], 'tokens': length, 'supervised_tokens': sum(b-a for a,b in spans)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=6)
    args = parser.parse_args()
    os.environ['TOKENIZERS_PARALLELISM'] = 'false'
    summary = json.loads((args.data / 'summary.json').read_text())
    index = [json.loads(line) for line in (args.data / 'token-index.jsonl').open()]
    by_id = {x['segment_id']: x for x in index}
    assert len(by_id) == len(index) == summary['eligible_segments']
    cursor = 0
    for item in index:
        assert item['token_offset'] == cursor
        cursor += item['tokens']
    assert (args.data / 'canonical-tokens.u32').stat().st_size == cursor * 4
    train = [json.loads(line) for line in (args.data / 'train.jsonl').open()]
    tail = [json.loads(line) for line in (args.data / 'unused-batch-tail.jsonl').open()]
    train_ids = {x['metadata']['segment_id'] for x in train}
    tail_ids = {x['metadata']['segment_id'] for x in tail}
    assert len(train_ids) == len(train) == summary['train_rows']
    assert len(train) % summary['global_batch_size'] == 0 and len(tail) < summary['global_batch_size']
    assert not train_ids & tail_ids and train_ids | tail_ids == set(by_id)
    for row in train + tail:
        assert row['metadata'] == by_id[row['metadata']['segment_id']]
    assert sum(x['metadata']['tokens'] for x in train) == summary['tokens']
    assert sum(b-a for x in train for a,b in x['metadata']['supervised_ranges']) == summary['supervised_tokens']
    source = Path(summary['source'])
    excluded = [json.loads(line) for line in (args.data / 'excluded.jsonl').open()]
    old_ids = {json.loads(line)['segment_id'] for line in (Path(summary['canonical_source']) / 'token-index.jsonl').open()}
    assert old_ids == {x['segment_id'] for x in index if x['sample_kind'] == 'build'} | {
        x['segment_id'] for x in excluded if x['sample_kind'] == 'build'}
    audit = [json.loads(line) for line in (args.data / 'case-audit.jsonl').open()]
    expected_summaries = {f"{a['case_id']}::summary-{mid}" for a in audit for mid in a['summary_ids']}
    assert expected_summaries == {x['segment_id'] for x in index if x['sample_kind'] == 'compaction'} | {
        x['segment_id'] for x in excluded if x['sample_kind'] == 'compaction'}
    rl = {r.lower() for r in json.loads((source / 'selected-rl-repositories.json').read_text())['all_rl_candidate_repositories']}
    assert not {x['repo'].lower() for x in index} & rl
    checked, kinds = 0, Counter()
    with (args.data / 'miles.jsonl').open() as messages, ProcessPoolExecutor(
            max_workers=args.workers, initializer=initialize,
            initargs=(str(args.data), str(source), summary['canonical_source'], summary['tokenizer'])) as pool:
        for batch in batched(zip(messages, index, strict=True), 48):
            tasks = [(json.loads(line), item) for line, item in batch]
            for result in pool.map(verify_row, tasks):
                checked += 1
                kinds[result['kind']] += 1
            if checked % 480 == 0 or checked == len(index):
                print(json.dumps({'checked': checked, 'total': len(index), 'kinds': kinds}), flush=True)
    for name, expected in summary['sha256'].items():
        h = hashlib.sha256()
        with (args.data / name).open('rb') as stream:
            for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b''):
                h.update(chunk)
        assert h.hexdigest() == expected, name
    result = {'verified': True, 'checked_segments': checked, 'checked_kinds': dict(kinds),
              'train_rows': len(train), 'train_cases': summary['train_cases'],
              'reasoning_tokens_inclusive': [1, 8192], 'original_build_tokens_unchanged': True,
              'original_build_messages_unchanged_except_loss_mask': True, 'summary_targets_match_db': True,
              'canonical_boundaries_without_splitting': True, 'rl_repository_overlap': 0,
              'output_hashes_verified': True, 'train_sha256': summary['sha256']['train.jsonl'],
              'limitation': 'Summary inputs reconstructed from DB and pinned source; historical HTTP snapshots unavailable.'}
    (args.data / 'verification.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
