"""Rebuild frozen HWE SFT with adopted summaries and whole-turn 1..8192 reasoning masks."""
import argparse
from array import array
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import sys
import time

from build_opencode_db_miles_sft import build_compaction_samples, digest
from hwe_native_sft_tokens import render_row
from prepare_hwe_sft_whole_view import mask_reasoning_turns

MAX_REASONING = 8192
MAX_CONTEXT = 262144


def file_sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def initialize(tokenizer_path, canonical_dir, source_hashes):
    from transformers import AutoTokenizer
    from tokenizers import Tokenizer
    global TOKENIZER, REASONING_TOKENIZER, INDEX, TOKENS, SOURCE_HASHES
    TOKENIZER = AutoTokenizer.from_pretrained(tokenizer_path, local_files_only=True)
    REASONING_TOKENIZER = Tokenizer.from_file(str(Path(tokenizer_path) / 'tokenizer.json'))
    INDEX = {x['segment_id']: x for x in
             (json.loads(line) for line in (Path(canonical_dir) / 'token-index.jsonl').open())}
    TOKENS = (Path(canonical_dir) / 'canonical-tokens.u32').open('rb')
    SOURCE_HASHES = source_hashes


def process_case(entry):
    rows = [json.loads(line) for line in Path(entry['miles_cases_path']).open()]
    assert len(rows) == entry['segments'], entry['case_id']
    adopted = set()
    for row in rows:
        assert digest(row) == SOURCE_HASHES[row['metadata']['segment_id']], entry['case_id']
        event = row['metadata'].get('compaction')
        if event and event['summary_valid']:
            adopted.add(event['message_id'])
    summaries = build_compaction_samples(entry, adopted) if adopted else []
    output, excluded, decisions = [], [], []
    for row in [*rows, *summaries]:
        meta = row['metadata']
        sid = meta['segment_id']
        kind = 'compaction' if meta.get('sample_kind') == 'compaction' else 'build'
        if kind == 'build':
            old = INDEX[sid]
            original_ranges = old['supervised_ranges']
        else:
            original_ranges = [[0, 0]]  # Used only to reuse the existing reasoning filter.
        kept, turn_decisions = mask_reasoning_turns(row, original_ranges, REASONING_TOKENIZER, MAX_REASONING)
        for message_index, length, reason, span in turn_decisions:
            decisions.append({'segment_id': sid, 'sample_kind': kind, 'message_index': message_index,
                              'reasoning_tokens': length, 'masked_reason': reason})
        if not kept:
            excluded.append({'segment_id': sid, 'sample_kind': kind, 'reason': 'all_masked'})
            continue
        if kind == 'build':
            length = old['canonical_length']
            TOKENS.seek(old['token_offset'] * 4)
            blob = TOKENS.read(length * 4)
            assert len(blob) == length * 4, sid
            ids = array('I'); ids.frombytes(blob)
            ranges = kept
        else:
            rendered = render_row(TOKENIZER, row)
            assert len(rendered['targets']) == 1 and rendered['targets'][0]['split'] is None, sid
            ids = array('I', rendered['ids'])
            blob = ids.tobytes()
            length = len(ids)
            ranges = [[t['start'], t['end']] for t in rendered['targets']]
        if length > MAX_CONTEXT:
            excluded.append({'segment_id': sid, 'sample_kind': kind,
                             'reason': 'over_262144', 'tokens': length})
            continue
        # These are the original canonical generation boundaries; no newline splitting.
        think = TOKENIZER.convert_tokens_to_ids('<think>')
        end_token = TOKENIZER.convert_tokens_to_ids('<|im_end|>')
        newline = TOKENIZER.encode('\n', add_special_tokens=False)
        for begin, end in ranges:
            assert list(ids[begin - 2:begin]) == [think, *newline], (sid, begin)
            assert list(ids[end - 2:end]) == [end_token, *newline], (sid, end)
        meta['sample_kind'] = kind
        item = {'segment_id': sid, 'instance_id': entry['case_id'], 'repo': entry['repo'],
                'source_batch': entry['source_batch'], 'sample_kind': kind,
                'canonical_length': length, 'tokens': length, 'supervised_ranges': ranges,
                'split_indices': [], 'canonical_sha256': hashlib.sha256(blob).hexdigest()}
        output.append((json.dumps(row, ensure_ascii=False), blob, item))
    audit = {'case_id': entry['case_id'], 'build_segments': len(rows), 'summary_samples': len(summaries),
             'summary_ids': [s['metadata']['summary_message_id'] for s in summaries],
             'restored_tool_results': sum(s['metadata']['restored_tool_results'] for s in summaries),
             'redacted_output_limit_fields': sum(s['metadata']['redacted_output_limit_fields'] for s in summaries),
             'source_snapshot_sha256': entry['snapshot_sha256']}
    return output, excluded, decisions, audit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--canonical', type=Path, required=True)
    parser.add_argument('--tokenizer', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--batch-size', type=int, default=32)
    args = parser.parse_args()
    assert sys.byteorder == 'little'
    os.environ['TOKENIZERS_PARALLELISM'] = 'false'
    source_summary = json.loads((args.canonical / 'summary.json').read_text())
    expected_sha = source_summary['source_sha256']
    entries = [json.loads(line) for line in (args.source / 'manifest/accepted.jsonl').open()]
    case_ids = {e['case_id'] for e in entries}
    assert len(case_ids) == len(entries)
    rl = set(json.loads((args.source / 'selected-rl-repositories.json').read_text())['all_rl_candidate_repositories'])
    assert not {e['repo'].lower() for e in entries} & {r.lower() for r in rl}
    source_hashes = {}
    source_digest = hashlib.sha256()
    print(json.dumps({'stage': 'verify_frozen_source'}), flush=True)
    with (args.source / 'data/miles.jsonl').open('rb') as stream:
        for line in stream:
            source_digest.update(line)
            row = json.loads(line)
            assert row['metadata']['instance_id'] in case_ids
            sid = row['metadata']['segment_id']
            assert sid not in source_hashes
            source_hashes[sid] = digest(row)
    assert source_digest.hexdigest() == expected_sha
    assert len(source_hashes) == sum(e['segments'] for e in entries)
    args.output.mkdir(exist_ok=False)
    shutil.copyfile(args.source / 'manifest/accepted.jsonl', args.output / 'source-manifest.jsonl')
    shutil.copyfile(args.source / 'selected-rl-repositories.json', args.output / 'selected-rl-repositories.json')
    started = time.time()
    items, masks, exclusions, counts = [], Counter(), Counter(), Counter()
    offset = 0
    with (args.output / 'canonical-tokens.u32').open('wb') as token_file, \
            (args.output / 'miles.jsonl').open('w') as messages, \
            (args.output / 'token-index.jsonl').open('w') as index, \
            (args.output / 'turn-mask-decisions.jsonl').open('w') as decisions_file, \
            (args.output / 'excluded.jsonl').open('w') as excluded_file, \
            (args.output / 'case-audit.jsonl').open('w') as audit_file, \
            ProcessPoolExecutor(max_workers=args.workers, initializer=initialize,
                                initargs=(str(args.tokenizer), str(args.canonical), source_hashes)) as pool:
        for number, (output, excluded, decisions, audit) in enumerate(pool.map(process_case, entries, chunksize=1), 1):
            audit_file.write(json.dumps(audit) + '\n')
            counts.update({key: audit[key] for key in ['build_segments', 'summary_samples',
                                                     'restored_tool_results', 'redacted_output_limit_fields']})
            for decision in decisions:
                decisions_file.write(json.dumps(decision) + '\n')
                masks[decision['sample_kind'] + '/' + (decision['masked_reason'] or 'supervised')] += 1
            for row in excluded:
                excluded_file.write(json.dumps(row) + '\n')
                exclusions[row['sample_kind'] + '/' + row['reason']] += 1
            for line, blob, item in output:
                item['token_offset'] = offset
                token_file.write(blob)
                offset += len(blob) // 4
                messages.write(line + '\n')
                index.write(json.dumps(item) + '\n')
                items.append({'input': [{'role': 'user', 'content': item['segment_id']}], 'metadata': item})
            if number % 100 == 0 or number == len(entries):
                progress = {'stage': 'build', 'cases': number, 'total': len(entries),
                            'eligible_segments': len(items), **counts, 'elapsed': time.time() - started}
                (args.output / 'progress.json').write_text(json.dumps(progress, indent=2) + '\n')
                print(json.dumps(progress), flush=True)
    random.Random(20260910).shuffle(items)
    complete = len(items) // args.batch_size * args.batch_size
    train = items[:complete]
    for name, rows in [('train.jsonl', train), ('unused-batch-tail.jsonl', items[complete:])]:
        (args.output / name).write_text(''.join(json.dumps(row) + '\n' for row in rows))
    summary = {'source_cases': len(entries), 'source_segments': len(source_hashes), **counts,
               'eligible_segments': len(items), 'train_rows': len(train),
               'train_cases': len({x['metadata']['instance_id'] for x in train}),
               'train_kinds': dict(Counter(x['metadata']['sample_kind'] for x in train)),
               'tokens': sum(x['metadata']['tokens'] for x in train),
               'supervised_tokens': sum(b-a for x in train for a,b in x['metadata']['supervised_ranges']),
               'supervised_turns': sum(len(x['metadata']['supervised_ranges']) for x in train),
               'by_kind': {kind: {'input_tokens': sum(x['metadata']['tokens'] for x in train if x['metadata']['sample_kind'] == kind),
                   'supervised_tokens': sum(b-a for x in train if x['metadata']['sample_kind'] == kind
                                            for a,b in x['metadata']['supervised_ranges'])} for kind in ['build', 'compaction']},
               'unused_batch_tail': len(items)-complete, 'excluded': dict(exclusions), 'mask_decisions': dict(masks),
               'reasoning_tokens_inclusive': [1, MAX_REASONING], 'max_context_tokens': MAX_CONTEXT,
               'global_batch_size': args.batch_size, 'seed': 20260910, 'rl_repository_overlap': 0,
               'source': str(args.source), 'source_sha256': expected_sha, 'canonical_source': str(args.canonical),
               'tokenizer': str(args.tokenizer), 'summary_requests': 'reconstructed; no historical HTTP snapshots',
               'elapsed': time.time()-started}
    print(json.dumps({'stage': 'hash_output'}), flush=True)
    summary['sha256'] = {p.name: file_sha(p) for p in args.output.iterdir()
                         if p.is_file() and p.name not in ['progress.json', 'summary.json']}
    summary['tokenizer_sha256'] = {name: file_sha(args.tokenizer / name)
                                   for name in ['tokenizer.json', 'tokenizer_config.json', 'chat_template.jinja']}
    (args.output / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    main()
