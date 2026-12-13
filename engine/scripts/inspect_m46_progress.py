"""Read-only compact observation of the fresh M46 trial owner and state."""
import json
import argparse
from collections import Counter
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--root', choices=('build/m46candidate-20261104-approved', 'build/m46url1'),
    default='build/m46candidate-20261104-approved')
args = parser.parse_args()
cohort = ROOT / args.root
for record_path in sorted(cohort.glob('*/*/r*/record.json')):
    record = json.loads(record_path.read_bytes())
    result = record.get('result') or {}
    item = dict(trial=record_path.parent.relative_to(cohort).as_posix(),
        status=record.get('status'), accepted=result.get('acceptance_success'))
    budget = cohort / 'qualification-budgets' / record_path.parent.relative_to(cohort)
    item['reserved_local_calls'] = len(list(budget.glob('call-*.json')))
    database = record_path.parent / 'state/localforge.sqlite3'
    if database.exists():
        connection = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
        connection.row_factory = sqlite3.Row
        try:
            tasks = [dict(row) for row in connection.execute(
                'SELECT substr(description,1,65) AS task,status,next_action FROM tasks ORDER BY priority DESC,created_at')]
            item['task_counts'] = dict(Counter(task['status'] for task in tasks))
            item['active_or_failed_tasks'] = [task for task in tasks if task['status'] not in ('pending', 'integrated')]
            attempts = [dict(row) for row in connection.execute(
                'SELECT ordinal,kind,status,failure_class FROM attempts ORDER BY created_at')]
            item['attempt_counts'] = dict(Counter(attempt['status'] for attempt in attempts))
            item['latest_attempt'] = attempts[-1] if attempts else None
            item['model_calls'] = connection.execute('SELECT count(*) FROM model_calls').fetchone()[0]
            item['recent_events'] = [dict(row) for row in connection.execute(
                "SELECT event_type,occurred_at FROM events WHERE event_type != 'benchmark_host_sample' ORDER BY sequence DESC LIMIT 3")]
            last_check = connection.execute("SELECT payload_json FROM events WHERE event_type='verification_completed' ORDER BY sequence DESC LIMIT 1").fetchone()
            if last_check:
                verification = json.loads(last_check[0])
                item['last_verification'] = {command['command_id']:command['status'] for command in verification['commands']}
        finally:
            connection.close()
    print(json.dumps(item))
