"""Native conductor process; owns the state lock, database and child runtime."""

from __future__ import annotations

import argparse
import asyncio
import signal
import time
import os
import threading
from pathlib import Path

from localforge.conductor.control import ControlService
from localforge.conductor.ipc import NamedPipeServer
from localforge.conductor.owner_lock import StateRootOwner
from localforge.config import Settings
from localforge.persistence.sqlite import SQLiteStore
from localforge.persistence.store import StateStore


async def serve(*, state_root: Path, assets_root: Path, settings: Settings,
                idle_seconds: float = 300, owned_stdin: bool = False) -> None:
    from localforge.conductor.runtime import LocalRuntimeFactory
    with StateRootOwner(state_root) as owner:
        database = SQLiteStore(state_root)
        runtime = LocalRuntimeFactory(assets_root, execution_backend=settings.sandbox.backend,settings=settings)
        control = ControlService(store=StateStore(database), owner=owner,
            settings=settings, runtime_factory=runtime)
        loop = asyncio.get_running_loop()
        last_request = time.monotonic()
        stopped = asyncio.Event()

        def stop_signal(*_args):
            loop.call_soon_threadsafe(stopped.set)

        signal.signal(signal.SIGINT, stop_signal)
        signal.signal(signal.SIGTERM, stop_signal)
        if owned_stdin:
            # A private parent pipe lets ELLA drain its own conductor on exit,
            # including abrupt parent death. Never listen on ordinary CLI stdin.
            def watch_parent():
                try:
                    os.read(0, 1)
                finally:
                    if not loop.is_closed():
                        stop_signal()
            threading.Thread(target=watch_parent, daemon=True).start()

        def handler(request):
            nonlocal last_request
            last_request = time.monotonic()
            return asyncio.run_coroutine_threadsafe(control.handle(request), loop).result()

        server = NamedPipeServer(owner.pipe_endpoint, handler)
        try:
            server.start()
            while not stopped.is_set():
                active = any(not job.done() for job in control._jobs.values())
                if not active and time.monotonic() - last_request >= idle_seconds:
                    break
                try:
                    await asyncio.wait_for(stopped.wait(), timeout=0.25)
                except TimeoutError:
                    pass
        finally:
            control.begin_shutdown()
            # Keep the loop available for any handler already waiting on it.
            await asyncio.to_thread(server.close)
            await control.close()
            await runtime.close()
            database.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='localforge conductor')
    parser.add_argument('--state-root', type=Path, required=True)
    parser.add_argument('--assets-root', type=Path, required=True)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--idle-seconds', type=float, default=300)
    parser.add_argument('--owned-stdin', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not 0.25 <= args.idle_seconds <= 86400:
        parser.error('idle-seconds must be between 0.25 and 86400')
    settings = Settings.from_toml(args.config) if args.config else Settings()
    asyncio.run(serve(state_root=args.state_root.resolve(), assets_root=args.assets_root.resolve(),
                      settings=settings, idle_seconds=args.idle_seconds, owned_stdin=args.owned_stdin))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
