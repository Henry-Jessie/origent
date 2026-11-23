"""Build Miles SFT rows directly from OpenCode SQLite/WAL and typed task results.

No Harbor import, ATIF input, synthetic trial tree, model call or raw-file rewrite.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess

from export_hwe_model_independent_trajectories import (
    normalize_arguments, opencode_state, read_opencode_session,
)
from export_hwe_miles_sft import build_segments


def digest(value):
    data=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return hashlib.sha256(data).hexdigest()


def build_compaction_samples(entry, adopted_ids):
    """Rebuild the single adopted summary request in a filtered HWE source case."""
    session_id, order, raw, parts = read_opencode_session(Path(entry['database']))
    snapshot = digest({'order': order, 'messages': raw, 'parts': parts})
    if snapshot != entry['snapshot_sha256']:
        raise ValueError(f"Source DB changed: {entry['case_id']}")
    _, events, _, _ = opencode_state(order, raw, parts)
    if len(events) > 1:
        raise ValueError(f"HWE source has multiple compactions: {entry['case_id']}")
    config_text = (Path(entry['trial_dir']) / 'config.json').read_text()
    # Eight frozen trials have unquoted [REDACTED] prefixes in output/max_tokens.
    # Those limits are unused here: the actual history boundary is in the DB.
    # Record its omission, without guessing a value or changing the source file.
    config_text, redacted_limits = re.subn(
        r'(?m)^([ \t]*"(?:output|max_tokens)"[ \t]*:[ \t]*)\[REDACTED\]\d*([ \t]*,?[ \t]*)$',
        r'\1null\2', config_text)
    config = json.loads(config_text)['agent']['kwargs']
    if config['version'] != '1.18.22':
        raise ValueError(f"Unsupported summary source version: {config['version']}")
    native = config['opencode_config']
    if native.get('plugin') or native.get('agent', {}).get('compaction'):
        raise ValueError(f"Custom compaction configuration: {entry['case_id']}")
    samples = []
    for event in events:
        mid = event['message_id']
        if not event['summary_valid'] or mid not in adopted_ids:
            continue
        message = raw[mid]
        trigger = next(p for p in parts[message['parentID']] if p['type'] == 'compaction')
        request = {'messages': [{'info': dict(raw[key], id=key), 'parts': parts.get(key, [])}
                                for key in order], 'summary': message, 'trigger': trigger}
        result = subprocess.run(
            ['node', str(Path(__file__).with_name('opencode_compaction_request.mjs'))],
            input=json.dumps(request, ensure_ascii=False), text=True, stdout=subprocess.PIPE, check=True)
        rebuilt = json.loads(result.stdout)
        response = {'role': 'assistant', 'content': event['content'], 'step_loss_mask': 1}
        if event['reasoning_content']:
            response['reasoning_content'] = event['reasoning_content']
        samples.append({'messages': [
            {'role': 'system', 'content': rebuilt['system'], 'step_loss_mask': 0},
            {'role': 'user', 'content': rebuilt['prompt'], 'step_loss_mask': 0}, response],
            'tools': [], 'metadata': {
                'instance_id': entry['case_id'], 'segment_id': f"{entry['case_id']}::summary-{mid}",
                'sample_kind': 'compaction', 'repo': entry['repo'], 'number': entry['number'],
                'base_commit': entry['base_sha'], 'source_database': entry['database'],
                'source_snapshot_sha256': snapshot, 'source_session_id': session_id,
                'source_trial': entry['trial_dir'], 'source_batch': entry['source_batch'],
                'opencode_version': '1.18.22', 'summary_message_id': mid,
                'trigger_message_id': message['parentID'], 'tail_start_id': event['tail_start_id'],
                'history_message_ids': rebuilt['history_ids'],
                'restored_tool_results': rebuilt['restored_tool_results'],
                'redacted_output_limit_fields': redacted_limits,
                'request_reconstruction': 'opencode-1.18.22-db-and-template',
                'request_sha256': digest({'system': rebuilt['system'], 'user': rebuilt['prompt']}),
                'source_instruction_has_constraint': entry['instruction_has_constraint'],
            }})
    if {r['metadata']['summary_message_id'] for r in samples} != set(adopted_ids):
        raise ValueError(f"Missing adopted summary: {entry['case_id']}")
    return samples


def build_case(entry, system_base, tools, version):
    database=Path(entry['database'])
    session_id, order, raw, parts=read_opencode_session(database)
    tool_parts, events, _, _=opencode_state(order,raw,parts)
    compact_ids={event['message_id'] for event in events}
    models={f"{m['providerID']}/{m['modelID']}" for m in raw.values()
            if m.get('role')=='assistant' and m.get('providerID') and m.get('modelID')}
    if len(models)!=1:
        raise ValueError(f"expected one model in {database}: {models}")
    model=next(iter(models))
    path=next(raw[mid]['path'] for mid in order if raw[mid]['role']=='assistant')
    system=(f"{system_base.rstrip()}\n\n<env>\n"
            f"  Working directory: {path['cwd']}\n"
            f"  Workspace root folder: {path['root']}\n</env>")
    messages=[{'role':'system','content':system,'select':False}]
    indexes={mid:i+1 for i,mid in enumerate(order)}
    seen_calls=set()
    stats=Counter({key:0 for key in ['user_turns','assistant_turns','selected_assistant_turns',
                                   'reasoning_turns','reasoning_chars','tool_call_turns','tool_messages']})
    reported_inputs=[]
    for mid in order:
        message=raw[mid]
        values=parts.get(mid,[])
        if mid in compact_ids:
            continue
        role=message['role']
        if role=='user':
            if any(p.get('type')=='compaction' or
                   (p.get('synthetic') is True and (p.get('metadata') or {}).get('compaction_continue') is True)
                   for p in values):
                continue
            text='\n\n'.join(p['text'] for p in values if p.get('type')=='text')
            if text:
                messages.append({'role':'user','content':text,'select':False,
                                 'source_step':{'format':'opencode-db','step_id':indexes[mid],'message_id':mid}})
                stats['user_turns']+=1
            continue
        if role!='assistant':
            raise ValueError(f'unsupported DB message role: {role}')
        calls=[]
        has_error=False
        for part in values:
            if part.get('type')!='tool':
                continue
            state=part['state']
            if state['status'] not in {'completed','error'}:
                raise ValueError(f"unfinished tool call: {part['callID']}")
            cid=part['callID']
            if cid in seen_calls:
                raise ValueError(f'duplicate tool call: {cid}')
            seen_calls.add(cid)
            has_error |= state['status']=='error'
            calls.append({'id':cid,'type':'function','function':{
                'name':part['tool'],'arguments':normalize_arguments(state['input'])}})
        text='\n\n'.join(p['text'] for p in values if p.get('type')=='text')
        reasoning='\n\n'.join(p['text'] for p in values if p.get('type')=='reasoning' and p.get('text'))
        selected=not has_error and message.get('finish') in {'stop','tool-calls'}
        assistant={'role':'assistant','content':text,'select':selected,
                   'source_step':{'format':'opencode-db','step_id':indexes[mid],
                                  'message_id':mid,'finish':message.get('finish')}}
        if reasoning:
            assistant['reasoning_content']=reasoning
        if calls:
            assistant['tool_calls']=calls
        messages.append(assistant)
        stats['assistant_turns']+=1
        stats['selected_assistant_turns']+=selected
        stats['reasoning_turns']+=bool(reasoning)
        stats['reasoning_chars']+=len(reasoning)
        stats['tool_call_turns']+=bool(calls)
        tokens=message.get('tokens')
        if tokens and tokens.get('input') is not None:
            cache=tokens.get('cache') or {}
            reported_inputs.append(tokens['input']+cache.get('read',0)+cache.get('write',0))
        for call in calls:
            state=tool_parts[call['id']]['state']
            content=state.get('output') if state['status']=='completed' else state.get('error')
            messages.append({'role':'tool','content':content or '',
                             'tool_call_id':call['id'],'select':False})
            stats['tool_messages']+=1
    if set(tool_parts)!=seen_calls:
        raise ValueError(f'unreferenced DB tool calls: {set(tool_parts)-seen_calls}')

    # Adapt DB ordinals to the existing segmenter's internal boundary fields.
    # No ATIF file or ATIF message payload is constructed or read.
    steps=[m['source_step']['step_id'] for m in messages if 'source_step' in m]
    boundaries=[]
    trailing_compactions=0
    for event in events:
        boundary=indexes[event['message_id']]
        later=[step for step in steps if step>boundary]
        if not later:
            trailing_compactions+=1
            continue
        if event['continuation_user'] is None:
            raise ValueError(f"compaction has no real continuation user: {event['message_id']}")
        event['atif_step_id']=boundary
        event['next_atif_step_id']=min(later)
        tail=event['tail_start_id']
        event['tail_start_atif_step_id']=indexes[tail] if tail is not None else None
        boundaries.append(event)
    internal={'format_version':'hwe-opencode-trajectory-v1','instance_id':entry['case_id'],
              'repo':entry['repo'],'number':entry['number'],'base_commit':entry['base_sha'],
              'messages':messages,'tools':tools,'context_events':boundaries,
              'agent':{'session_id':session_id},'artifacts':{'trial_root':entry['trial_dir']}}
    segments=build_segments(internal)
    snapshot_hash=digest({'order':order,'messages':raw,'parts':parts})
    for segment in segments:
        metadata=segment['metadata']
        metadata.update(source_format='opencode-db',source_database=str(database),
                        source_snapshot_sha256=snapshot_hash,model=model,opencode_version=version,
                        coordinator_result=entry['coordinator_result'])
        if 'compaction' in metadata:
            compact=metadata['compaction']
            compact['db_summary_step_id']=compact.pop('atif_step_id')
            compact['db_tail_start_step_id']=compact.pop('tail_start_atif_step_id')
    audit={'case_id':entry['case_id'],'repo':entry['repo'],'segments':len(segments),
           'database':str(database),'wal_present':Path(str(database)+'-wal').exists(),
           'session_id':session_id,'snapshot_sha256':snapshot_hash,**stats,
           'compactions':len(events),'trailing_compactions':trailing_compactions,
           'max_reported_input_tokens':max(reported_inputs) if reported_inputs else None}
    return segments,audit


def validate_source(entry):
    path=Path(entry['coordinator_result'])
    if hashlib.sha256(path.read_bytes()).hexdigest()!=entry['coordinator_sha256']:
        raise ValueError(f'coordinator result changed: {path}')
    record=json.loads(path.read_text())
    response=record['server_response']
    if not (record['case_id']==entry['case_id'] and record['status']=='passed'
            and record['reward']==1 and record['error'] is None
            and response['exit_status']=='Submitted' and response['error'] is None
            and response['eval_report']['reward']==1):
        raise ValueError(f"not a strict successful result: {entry['case_id']}")
    trial=Path(entry['trial_dir'])
    if (trial/'verifier/reward.txt').read_text().strip() not in {'1','1.0'}:
        raise ValueError(f"verifier reward mismatch: {entry['case_id']}")
    for name in ['model.patch','target.log','regression.log']:
        path=trial/'verifier'/name
        if not path.is_file() or path.stat().st_size==0:
            raise ValueError(f'missing verifier evidence: {path}')
    if (trial/'exception.txt').exists():
        raise ValueError(f'exception artifact exists: {trial}')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--assets-dir',type=Path,required=True)
    parser.add_argument('--opencode-version',required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    out=args.output_dir
    out.mkdir(parents=True,exist_ok=True)
    if any((out/name).exists() for name in ['miles.jsonl','miles.jsonl.partial','summary.json']):
        raise FileExistsError(out)
    entries=[json.loads(line) for line in args.manifest.read_text().splitlines() if line.strip()]
    if len({e['case_id'] for e in entries})!=len(entries):
        raise ValueError('duplicate Case IDs in manifest')
    system_path=args.assets_dir/'opencode-system-base.txt'
    tools_path=args.assets_dir/'opencode-tools.json'
    system_base=system_path.read_text()
    tools=json.loads(tools_path.read_text())
    totals=Counter()
    by_repo=Counter()
    with (out/'miles.jsonl.partial').open('w') as data, (out/'cases.jsonl.partial').open('w') as cases:
        for index,entry in enumerate(entries,1):
            validate_source(entry)
            segments,audit=build_case(entry,system_base,tools,args.opencode_version)
            for row in segments:
                data.write(json.dumps(row,ensure_ascii=False)+'\n')
            cases.write(json.dumps(audit,ensure_ascii=False)+'\n')
            data.flush();cases.flush()
            for key in ['segments','assistant_turns','selected_assistant_turns','reasoning_turns',
                        'reasoning_chars','tool_messages','compactions']:
                totals[key]+=audit[key]
            by_repo[entry['repo']]+=1
            print(json.dumps({'processed':index,'total':len(entries),**audit}),flush=True)
    (out/'miles.jsonl.partial').replace(out/'miles.jsonl')
    (out/'cases.jsonl.partial').replace(out/'cases.jsonl')
    summary={'cases':len(entries),**totals,'by_repo':dict(by_repo),
             'builder':'direct-opencode-db','harbor_atif_read':False,
             'system_sha256':hashlib.sha256(system_path.read_bytes()).hexdigest(),
             'tools_sha256':hashlib.sha256(tools_path.read_bytes()).hexdigest(),
             'manifest_sha256':hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
             'output_sha256':hashlib.sha256((out/'miles.jsonl').read_bytes()).hexdigest()}
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary),flush=True)


if __name__=='__main__':
    main()
