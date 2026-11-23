"""Render official Qwen messages and identify exact supervised prefix views.

A view ends at a supervised empty-reasoning turn whose newline straddles the
generation boundary. The next view reuses canonical history, never the split
newline from the previous target. Model templates and source messages stay intact.
"""
from bisect import bisect_left, bisect_right


def render_row(tokenizer, row):
    messages, tools = row['messages'], row['tools']

    def render(ms, generation=False):
        return tokenizer.apply_chat_template(
            ms, tools=tools, tokenize=False, add_generation_prompt=generation,
            preserve_thinking=True, enable_thinking=True,
        )

    text = render(messages)
    encoded = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)
    ids, offsets = encoded['input_ids'], encoded['offset_mapping']
    starts = [a for a, _ in offsets]
    views, targets, pending = [], [], []
    newline = tokenizer.encode('\n', add_special_tokens=False)
    for index, message in enumerate(messages):
        if message['role'] != 'assistant' or message.get('step_loss_mask') != 1:
            continue
        prefix, complete = render(messages[:index], True), render(messages[:index + 1])
        if not complete.startswith(prefix) or not text.startswith(complete):
            raise ValueError(f'Non-prefix-preserving assistant: {index}')
        start_char, end_char = len(prefix), len(complete)
        end = bisect_left(starts, end_char)
        if end < len(ids) and starts[end] != end_char:
            raise ValueError(f'Assistant end is inside a token: {index}')
        start = bisect_left(starts, start_char)
        split = None
        if start == len(ids) or starts[start] != start_char:
            start = bisect_right(starts, start_char) - 1
            a, b = offsets[start]
            if text[a:b] != '\n\n' or start_char != a + 1:
                raise ValueError(f'Unexpected generation-boundary token: {index}')
            split = {'index': start, 'left': newline, 'right': newline}
        # For a split token, only the second newline belongs to the response.
        target = {'message_index': index, 'start': start, 'end': end,
                  'start_char': start_char, 'end_char': end_char, 'split': split}
        targets.append(target)
        pending.append(target)
        if split is not None:
            views.append({'end': end, 'targets': pending, 'split': split})
            pending = []
    if pending:
        views.append({'end': pending[-1]['end'], 'targets': pending, 'split': None})
    return {'text': text, 'ids': ids, 'targets': targets, 'views': views}


def materialize_view(rendered, view):
    ids = list(rendered['ids'][:view['end']])
    mask = [0] * len(ids)
    for target in view['targets']:
        mask[target['start']:target['end']] = [1] * (target['end'] - target['start'])
    split = view['split']
    if split is not None:
        index = split['index']
        ids[index:index + 1] = split['left'] + split['right']
        mask[index:index + 1] = [0] * len(split['left']) + [1] * len(split['right'])
    return ids, mask


def materialize_single_sequence(canonical_ids, ranges, split_indices):
    """Keep one sequence; split only supervised empty-thinking boundaries.

    Earlier split tokens remain split in later history. This is the explicitly
    accepted difference from stateless inference's canonical retokenization.
    """
    ids = list(canonical_ids)
    mask = [0] * len(ids)
    for start, end in ranges:
        mask[start:end] = [1] * (end - start)
    for index in reversed(split_indices):
        if ids[index - 1:index + 2] != [248068, 271, 248069]:
            raise ValueError(f'Unexpected Qwen empty-thinking boundary at {index}')
        ids[index:index + 1] = [198, 198]
        mask[index:index + 1] = [0, 1]
    return ids, mask


def row_statistics(rendered):
    views, targets = rendered['views'], rendered['targets']
    return {
        'tokens': len(rendered['ids']),
        'supervised_tokens': sum(t['end'] - t['start'] for t in targets),
        'supervised_turns': len(targets),
        'boundary_splits': sum(t['split'] is not None for t in targets),
        'exact_views': len(views),
        'exact_training_tokens': sum(
            v['end'] + (len(v['split']['left']) + len(v['split']['right']) - 1
                        if v['split'] is not None else 0) for v in views),
    }
