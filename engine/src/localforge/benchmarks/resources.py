"""Bounded read-only host sampling; never accepts a model-selected command."""

from __future__ import annotations

import asyncio
import ctypes
import os
import subprocess
from ctypes import wintypes
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


def cpu_percent(previous, current):
    if previous is None or current is None:
        return None
    idle, kernel, user = (end - start for start, end in zip(previous, current, strict=True))
    total = kernel + user  # Kernel time includes idle time.
    if min(idle, kernel, user) < 0 or total <= 0 or idle > total:
        return None
    return 100.0 * (total - idle) / total


def parse_gpu_sample(output):
    rows = [line.strip() for line in output.splitlines() if line.strip()]
    if len(rows) != 1:
        return None  # This qualification measures one GPU; never guess an aggregate.
    values = [part.strip() for part in rows[0].split(',')]
    if (len(values) != 3 or not values[0].startswith('GPU-') or len(values[0]) > 128
        or not all(len(value) <= 10 and value.isascii() and value.isdecimal() for value in values[1:])):
        return None
    used, free = map(int, values[1:])
    if max(used, free) > 2**31 - 1:
        return None
    return values[0], used, free


class _MemoryStatus(ctypes.Structure):
    _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD),
        *[(name, ctypes.c_ulonglong) for name in ('total_phys', 'avail_phys', 'total_page',
            'avail_page', 'total_virtual', 'avail_virtual', 'avail_extended')]]


class WindowsProbe:
    def __init__(self):
        self.previous = None
        self.kernel = None
        self.system = self.windows = None
        if os.name == 'nt':
            self.kernel = ctypes.WinDLL('kernel32', use_last_error=True, winmode=0x800)
            self.kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(_MemoryStatus)]
            self.kernel.GlobalMemoryStatusEx.restype = wintypes.BOOL
            self.kernel.GetSystemTimes.argtypes = [ctypes.POINTER(wintypes.FILETIME)] * 3
            self.kernel.GetSystemTimes.restype = wintypes.BOOL
            self.system = self._directory('GetSystemDirectoryW')
            self.windows = self._directory('GetWindowsDirectoryW')

    def _directory(self, function):
        buffer = ctypes.create_unicode_buffer(32768)
        operation = getattr(self.kernel, function)
        operation.argtypes = [wintypes.LPWSTR, wintypes.UINT]
        operation.restype = wintypes.UINT
        size = operation(buffer, len(buffer))
        return Path(buffer.value) if 0 < size < len(buffer) else None

    def __call__(self):
        ram = current = gpu = None
        if self.kernel:
            memory = _MemoryStatus()
            memory.length = ctypes.sizeof(memory)
            if self.kernel.GlobalMemoryStatusEx(ctypes.byref(memory)) and memory.avail_phys <= memory.total_phys:
                ram = memory.total_phys - memory.avail_phys
            if (os.cpu_count() or 0) <= 64:
                values = [wintypes.FILETIME() for _ in range(3)]
                if self.kernel.GetSystemTimes(*(ctypes.byref(value) for value in values)):
                    current = tuple((value.dwHighDateTime << 32) | value.dwLowDateTime for value in values)
        cpu = cpu_percent(self.previous, current)
        self.previous = current
        if self.system and self.windows:
            executable = self.system / 'nvidia-smi.exe'
            if executable.is_file() and not executable.is_symlink():
                try:
                    result = subprocess.run([str(executable), '--query-gpu=uuid,memory.used,memory.free',
                        '--format=csv,noheader,nounits'], shell=False, cwd=self.system,
                        env={'SystemRoot': str(self.windows), 'WINDIR': str(self.windows), 'PATH': str(self.system),
                            **{key: os.environ[key] for key in ('ProgramFiles', 'ProgramW6432') if key in os.environ}},
                        capture_output=True, text=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
                    if result.returncode == 0 and len(result.stdout) <= 65536:
                        gpu = parse_gpu_sample(result.stdout)
                except (OSError, subprocess.SubprocessError, UnicodeError):
                    pass
        return {'ram_bytes': ram, 'cpu_percent': cpu, 'cpu_times_available': current is not None,
            'gpu_id': gpu[0] if gpu else None, 'vram_mib': gpu[1] if gpu else None,
            'vram_free_mib': gpu[2] if gpu else None}


class ResourceSampler:
    def __init__(self, sink, *, probe=None, interval_seconds=2.0, max_samples=20000):
        if not 0.01 <= interval_seconds <= 60 or type(max_samples) is not int or not 2 <= max_samples <= 20000:
            raise ValueError('invalid_host_sampling_limits')
        self.sink, self.probe = sink, probe or WindowsProbe()
        self.interval_seconds, self.max_samples = interval_seconds, max_samples
        self.session_id, self.sequence = str(uuid4()), 0
        self.stop = asyncio.Event()
        self.job = None

    async def _sample(self):
        values = await asyncio.to_thread(self.probe)
        self.sequence += 1
        self.sink({**values, 'sampling_session': self.session_id, 'sample_sequence': self.sequence,
            'observed_at': datetime.now(UTC).isoformat(), 'scope': 'whole_host_single_gpu',
            'nominal_interval_seconds': self.interval_seconds})

    async def _run(self):
        while not self.stop.is_set():
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=self.interval_seconds)
                return
            except TimeoutError:
                pass
            if self.sequence >= self.max_samples - 1:
                self.sink({'sampling_session': self.session_id, 'sampling_limit_reached': True})
                return
            await self._sample()

    async def __aenter__(self):
        await self._sample()
        self.job = asyncio.create_task(self._run())
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        self.stop.set()
        try:
            await self.job
        finally:
            await self._sample()
        self.sink({'sampling_session': self.session_id, 'sampling_complete': True, 'sample_count': self.sequence})
