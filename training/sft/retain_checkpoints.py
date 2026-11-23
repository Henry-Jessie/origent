"""Keep the latest two checkpoints, using the current Megatron DCP layout."""
import json
from pathlib import Path
import re
import shutil


def retain_latest_two(args, rollout_id, checkpoint_dir, hf_checkpoint_dir):
    root = Path(args.save)
    current = Path(checkpoint_dir)
    assert current == root / f'iter_{rollout_id:07d}'
    assert int((root / 'latest_checkpointed_iteration.txt').read_text()) == rollout_id
    assert (current / '.metadata').is_file()
    checkpoints = sorted((int(p.name[5:]), p) for p in root.iterdir()
                         if re.fullmatch(r'iter_\d{7}', p.name)
                         and p.is_dir() and not p.is_symlink()
                         and int(p.name[5:]) <= rollout_id)
    removed = []
    for step, checkpoint in checkpoints[:-2]:
        if hf_checkpoint_dir is not None:
            old_hf = Path(args.save_hf.format(rollout_id=step))
            assert old_hf.parent == Path(hf_checkpoint_dir).parent and not old_hf.is_symlink()
            if old_hf.exists():
                shutil.rmtree(old_hf)
        (root / 'rollout' / f'global_dataset_state_dict_{step}.pt').unlink(missing_ok=True)
        shutil.rmtree(checkpoint)
        removed.append(step)
    print(json.dumps({'checkpoint_retention': {'saved': rollout_id,
        'kept': [step for step, _ in checkpoints[-2:]], 'removed': removed}}), flush=True)
