"""Export safe conductor counters only when their measurement coverage agrees.

No prompts, tool arguments, model audit files or guest output are read here.
An old or interrupted event stream stays unavailable rather than becoming zero.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from uuid import UUID

from pydantic import Field

from localforge.domain._base import SchemaModel


class EventMeasurements(SchemaModel):
    inference_queue_ms: int | None = Field(default=None, ge=0)
    sandbox_cold_start_ms: int | None = Field(default=None, ge=0)
    malformed_output_rate: float | None = Field(default=None, ge=0, le=1)
    truncated_output_rate: float | None = Field(default=None, ge=0, le=1)
    peak_vram_mib: int | None = Field(default=None, ge=0)
    minimum_free_vram_mib: int | None = Field(default=None, ge=0)
    peak_ram_bytes: int | None = Field(default=None, ge=0)
    peak_cpu_percent: float | None = Field(default=None, ge=0, le=100)
    host_resource_samples: int = Field(default=0, ge=0)


def _counter(value):
    return type(value) is int and 0 <= value <= 2**63 - 1


def collect_verification_duration(database, project_id) -> int | None:
    """Sum complete durable check timings without using capped public details.

    SQL runs take precedence over their duplicate runtime events, as in reports.
    Missing or conflicting measurements remain unavailable rather than zero.
    """
    timings = {}

    def add(run_id, commands):
        try:
            parsed = UUID(run_id)
        except (ValueError, TypeError, AttributeError):
            return False
        if parsed.version != 4 or str(parsed) != run_id or not isinstance(commands, list) or not commands:
            return False
        values = []
        for command in commands:
            if not isinstance(command, dict) or not _counter(command.get('duration_ms')):
                return False
            values.append(command['duration_ms'])
        values = tuple(values)
        if run_id in timings and timings[run_id] != values:
            return False
        timings[run_id] = values
        return True

    with database.read_transaction() as connection:
        for row in connection.execute(
            'SELECT v.id,v.command_summary_json FROM verification_runs v '
            'JOIN attempts a ON a.id=v.attempt_id JOIN tasks t ON t.id=a.task_id '
            'WHERE t.project_id=?', (str(project_id),)
        ):
            if not add(row['id'], json.loads(row['command_summary_json'])):
                return None
        sql_ids = set(timings)
        for row in connection.execute(
            "SELECT payload_json FROM events WHERE project_id=? AND event_type='verification_completed'",
            (str(project_id),)
        ):
            payload = json.loads(row['payload_json'])
            if not isinstance(payload, dict):
                return None
            run_id = payload.get('run_id')
            if isinstance(run_id, str) and run_id in sql_ids:
                continue
            if not add(run_id, payload.get('commands')):
                return None
    total = sum(sum(values) for values in timings.values())
    return total if timings and _counter(total) else None


def measure_events(events: Iterable[Mapping]) -> EventMeasurements:
    usages = summaries = responses = malformed = truncated = 0
    queue_count = queue_ms = starts = start_ms = 0
    queue_valid = summaries_valid = starts_valid = True
    requested, finished, audit_keys = set(), set(), set()
    usage_by_key, audited_by_key = {}, {}
    host = _HostMeasurements()
    for event in events:
        kind = event['event_type']
        payload = json.loads(event['payload_json'])
        if kind == 'local_model_usage':
            usages += 1
            key = (event['attempt_id'], payload.get('role'))
            usage_by_key[key] = usage_by_key.get(key, 0) + 1
        elif kind == 'model_exchange_summary':
            summaries += 1
            counts = [payload.get(key) for key in ('responses', 'malformed', 'truncated', 'exchanges')]
            key = (event['attempt_id'], payload.get('role'))
            if (not all(_counter(value) for value in counts) or not key[0]
                or key[1] not in {'worker', 'reviewer'} or key in audit_keys):
                summaries_valid = False
                continue
            audit_keys.add(key)
            count, bad, cut, exchanges = counts
            if bad + cut > count or count > exchanges:
                summaries_valid = False
                continue
            responses += count
            malformed += bad
            truncated += cut
            if count:
                audited_by_key[key] = count
        elif kind == 'runtime_timing' and payload.get('measurement') == 'inference_queue_ms':
            value = payload.get('duration_ms')
            queue_count += 1
            if not _counter(value):
                queue_valid = False
            else:
                queue_ms += value
        elif kind == 'sandbox_requested':
            identity = payload.get('run_id')
            if not isinstance(identity, str) or identity in requested:
                starts_valid = False
            requested.add(identity)
        elif kind in {'sandbox_stopped', 'sandbox_state_unknown'}:
            identity, value = payload.get('run_id'), payload.get('cold_start_ms')
            starts += 1
            if not _counter(value) or identity in finished or identity not in requested:
                starts_valid = False
            else:
                start_ms += value
            finished.add(identity)
        elif kind == 'benchmark_host_sample':
            host.add(payload)
    covered = (summaries_valid and summaries > 0 and responses == usages
               and audited_by_key == usage_by_key)
    return EventMeasurements(
        inference_queue_ms=queue_ms if covered and queue_valid and queue_count == summaries else None,
        sandbox_cold_start_ms=start_ms if starts_valid and starts > 0 and requested == finished else None,
        malformed_output_rate=malformed / responses if covered and responses else None,
        truncated_output_rate=truncated / responses if covered and responses else None,
        **host.result(),
    )


class _HostMeasurements:
    def __init__(self):
        self.sessions = {}
        self.valid = self.ram_valid = self.cpu_valid = self.gpu_valid = True
        self.gpu_id = None
        self.ram = self.cpu = self.vram = self.free = None
        self.samples = 0

    def add(self, payload):
        identity = payload.get('sampling_session')
        if not isinstance(identity, str) or not 1 <= len(identity) <= 128:
            self.valid = False
            return
        session = self.sessions.setdefault(identity, {'count': 0, 'complete': False})
        if payload.get('sampling_limit_reached') or session['complete']:
            self.valid = False
            return
        if payload.get('sampling_complete') is True:
            session['complete'] = True
            if payload.get('sample_count') != session['count'] or session['count'] < 2:
                self.valid = False
            return
        session['count'] += 1
        self.samples += 1
        if payload.get('sample_sequence') != session['count'] or payload.get('scope') != 'whole_host_single_gpu':
            self.valid = False
        ram, cpu = payload.get('ram_bytes'), payload.get('cpu_percent')
        if not _counter(ram):
            self.ram_valid = False
        else:
            self.ram = max(self.ram or 0, ram)
        if payload.get('cpu_times_available') is not True:
            self.cpu_valid = False
        if cpu is not None or session['count'] > 1:
            if type(cpu) not in (int, float) or not 0 <= cpu <= 100:
                self.cpu_valid = False
            else:
                self.cpu = max(self.cpu or 0, cpu)
        used, free, gpu_id = payload.get('vram_mib'), payload.get('vram_free_mib'), payload.get('gpu_id')
        if not _counter(used) or not _counter(free) or not isinstance(gpu_id, str):
            self.gpu_valid = False
        elif self.gpu_id is not None and self.gpu_id != gpu_id:
            self.gpu_valid = False
        else:
            self.gpu_id = gpu_id
            self.vram = max(self.vram or 0, used)
            self.free = min(self.free, free) if self.free is not None else free

    def result(self):
        covered = self.valid and bool(self.sessions) and all(item['complete'] for item in self.sessions.values())
        return {'peak_ram_bytes': self.ram if covered and self.ram_valid else None,
            'peak_cpu_percent': self.cpu if covered and self.cpu_valid else None,
            'peak_vram_mib': self.vram if covered and self.gpu_valid else None,
            'minimum_free_vram_mib': self.free if covered and self.gpu_valid else None,
            'host_resource_samples': self.samples}


def collect_event_measurements(database, project_id) -> EventMeasurements:
    def events():
        cursor = 0
        while True:
            rows = database.fetch_all(
                "SELECT sequence,event_type,payload_json,attempt_id FROM events WHERE project_id=? "
                "AND sequence>? AND event_type IN ('local_model_usage','model_exchange_summary',"
                "'runtime_timing','sandbox_requested','sandbox_stopped','sandbox_state_unknown','benchmark_host_sample') "
                "ORDER BY sequence LIMIT 1000", (str(project_id), cursor))
            if not rows:
                return
            yield from rows
            cursor = rows[-1]['sequence']
    return measure_events(events())
