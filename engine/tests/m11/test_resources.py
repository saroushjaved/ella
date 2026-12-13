from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from localforge.benchmarks.resources import (
    ResourceSampler,
    WindowsProbe,
    cpu_percent,
    parse_gpu_sample,
)
from localforge.benchmarks.telemetry import measure_events
from tests.m11.test_telemetry import event


def sample(sequence, *, session='s1', **overrides):
    return {'sampling_session': session, 'sample_sequence': sequence,
        'scope': 'whole_host_single_gpu', 'ram_bytes': 1000 * sequence,
        'cpu_percent': None if sequence == 1 else 25.0, 'cpu_times_available': True,
        'gpu_id': 'GPU-123', 'vram_mib': 4000 + sequence, 'vram_free_mib': 3000 - sequence, **overrides}


def stream(*samples):
    return [event('benchmark_host_sample', **value) for value in samples]


def complete():
    return stream(sample(1), sample(2), {'sampling_session': 's1', 'sampling_complete': True, 'sample_count': 2})


def test_cpu_delta_subtracts_idle_from_kernel_plus_user():
    assert cpu_percent((100, 200, 100), (120, 240, 160)) == 80.0
    for previous, current in [(None, (0, 0, 0)), ((0, 0, 0), None),
        ((0, 0, 0), (0, 0, 0)), ((10, 10, 10), (0, 0, 0)), ((0, 0, 0), (20, 1, 1))]:
        assert cpu_percent(previous, current) is None


def test_gpu_csv_parser_refuses_unknown_multi_gpu_and_unbounded_values():
    assert parse_gpu_sample('GPU-123, 5123, 1984\n') == ('GPU-123', 5123, 1984)
    for value in ('', 'GPU-123, N/A, 200', 'GPU-123, -1, 2', 'GPU-123, 1, 2\nGPU-456, 1, 2',
                  'name, 1, 2', 'GPU-123, ' + '9' * 10000 + ', 2', 'GPU-123, ١, 2'):
        assert parse_gpu_sample(value) is None


def test_complete_resource_scope_records_sampled_peaks_and_minimum_headroom():
    result = measure_events(complete())
    assert result.peak_ram_bytes == 2000 and result.peak_cpu_percent == 25.0
    assert result.peak_vram_mib == 4002 and result.minimum_free_vram_mib == 2998
    assert result.host_resource_samples == 2


@pytest.mark.parametrize('extra', [[], [{'sampling_session': 's1', 'sampling_complete': True, 'sample_count': 3}],
    [{'sampling_session': 's1', 'sampling_limit_reached': True}],
    [sample(2), {'sampling_session': 's1', 'sampling_complete': True, 'sample_count': 3}]])
def test_interrupted_mismatched_limited_or_duplicate_stream_has_no_claimed_peak(extra):
    result = measure_events(stream(sample(1), sample(2), *extra))
    assert result.peak_ram_bytes is result.peak_cpu_percent is result.peak_vram_mib is None


def test_missing_cpu_or_gpu_never_inherits_previous_sample_measurement():
    result = measure_events(stream(sample(1), sample(2, cpu_times_available=False, gpu_id=None,
        vram_mib=None, vram_free_mib=None), {'sampling_session': 's1', 'sampling_complete': True, 'sample_count': 2}))
    assert result.peak_ram_bytes == 2000
    assert result.peak_cpu_percent is result.peak_vram_mib is result.minimum_free_vram_mib is None


def test_restart_sampling_requires_every_session_to_be_completed():
    result = measure_events(complete() + stream(sample(1, session='s2')))
    assert result.peak_ram_bytes is None


def test_sampler_stops_drains_and_persists_initial_final_samples_on_failure():
    records = []
    def probe():
        return {'ram_bytes': 123, 'cpu_percent': 10.0, 'cpu_times_available': True,
                'gpu_id': 'GPU-123', 'vram_mib': 4000, 'vram_free_mib': 3000}

    async def scenario():
        sampler = ResourceSampler(records.append, probe=probe)
        with pytest.raises(RuntimeError, match='injected'):
            async with sampler:
                raise RuntimeError('injected')
        assert sampler.job.done()

    asyncio.run(scenario())
    assert [item.get('sample_sequence') for item in records] == [1, 2, None]
    assert records[-1]['sampling_complete'] is True
    assert measure_events(stream(*records)).peak_ram_bytes == 123


def test_sampling_limit_records_unavailability_and_never_grows_without_bound():
    records = []
    ready = None

    def sink(item):
        records.append(item)
        if item.get('sampling_limit_reached'):
            ready.set()

    async def scenario():
        nonlocal ready
        ready = asyncio.Event()
        async with ResourceSampler(sink, probe=lambda: sample(1), interval_seconds=0.01, max_samples=2):
            await asyncio.wait_for(ready.wait(), timeout=1)

    asyncio.run(scenario())
    assert len(records) == 4 and records[-1]['sample_count'] == 2
    assert measure_events(stream(*records)).peak_ram_bytes is None


def test_windows_gpu_query_is_fixed_and_receives_no_credential_environment(tmp_path, monkeypatch):
    (tmp_path / 'nvidia-smi.exe').write_bytes(b'never executed')
    probe = WindowsProbe.__new__(WindowsProbe)
    probe.previous = probe.kernel = None
    probe.system = probe.windows = tmp_path
    monkeypatch.setenv('ProgramFiles', 'trusted-os-program-files')
    monkeypatch.setenv('OPENAI_API_KEY', 'PRIVATE_KEY')
    observed = []

    def run(arguments, **options):
        observed.append((arguments, options))
        return SimpleNamespace(returncode=0, stdout='GPU-123, 5000, 2000\n')

    monkeypatch.setattr('localforge.benchmarks.resources.subprocess.run', run)
    result = probe()
    assert result['vram_mib'] == 5000 and result['vram_free_mib'] == 2000
    arguments, options = observed[0]
    assert arguments == [str(tmp_path / 'nvidia-smi.exe'), '--query-gpu=uuid,memory.used,memory.free',
                         '--format=csv,noheader,nounits']
    assert options['shell'] is False and options['timeout'] == 5 and options['cwd'] == tmp_path
    assert options['env']['PATH'] == str(tmp_path) and 'OPENAI_API_KEY' not in options['env']
