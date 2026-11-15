"""Reproduce the blocked startup's path length in a fresh model-free repository."""
import json
import argparse
import traceback
from pathlib import Path
from uuid import UUID

from localforge.repository import RepositoryManager
from localforge.benchmarks.harness import implementation_hash

ROOT = Path(__file__).resolve().parents[1]
trial = ROOT / 'build/m46candidate-20261104-approved/url_shortener/w1-s1-r1-a0/r001'
marker_path = next((trial / 'state/projects').glob('*/worktree-markers/*/*/*.json'))
marker = json.loads(marker_path.read_bytes())
original_state = marker_path.parents[3]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--shorter', action='store_true')
args = parser.parse_args()
replay = ROOT / ('build/m46-worktree-replay-20261104-short' if args.shorter else 'build/m46-worktree-replay-20261104-2')
replay.mkdir(exist_ok=False)
repo = replay / 'repo'
repo.mkdir()
padding = len(str(original_state)) - len(str(replay)) - 1 - (2 if args.shorter else 0)
assert 1 <= padding <= 200
state = replay / ('s' * padding)
manager = RepositoryManager(repo, state)
admission = manager.admit(create_repo=True, integration_ref='refs/localforge/replay')
result = dict(source_sha256=implementation_hash(), original_state_length=len(str(original_state)),
    replay_state_length=len(str(state)), original_worktree_length=len(marker['path']),
    model_calls=0, cloud_calls=0)
try:
    workspace = manager.create_attempt_workspace(
        operation_id=UUID(marker['operation_id']), project_id=UUID(marker['project_id']),
        task_id=UUID(marker['task_id']), attempt_id=UUID(marker['attempt_id']),
        base_sha=admission.initial_sha)
    result.update(status='passed', worktree=str(workspace.path))
except Exception as exc:
    result.update(status='failed', error_type=type(exc).__name__, error=str(exc),
        traceback=traceback.format_exc())
path = replay / 'result.json'
with path.open('x', encoding='utf-8') as output:
    json.dump(result, output, indent=2)
print(json.dumps(result, indent=2))
