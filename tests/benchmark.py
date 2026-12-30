"""Measure filename/content queries over a throwaway folder of real files."""

import argparse
import os
import statistics
import tempfile
import time
from contextlib import closing
from pathlib import Path

from ella import catalog as c
from ella import worker


def measure(db, count):
    queries = [
        "scope",
        "filter",
        "transformer analysis",
        "oscilloscope",
        "revision 180",
        "manual",
        "sensor transient",
        "nonexistentkeyword",
        "circuits",
        "component",
    ]
    durations = []
    for i in range(100):
        query = queries[i % len(queries)]
        start = time.perf_counter()
        with closing(c.connect(readonly=True)) as view:
            matches = c.search(view, query, limit=51)
        durations.append(1000 * (time.perf_counter() - start))
        if query == "nonexistentkeyword":
            assert not matches
        elif count >= 1000:
            assert matches, query
    print(
        f"{len(durations)} cold-connection searches over {count:,} documents, "
        f"median {statistics.median(durations):.2f} ms, p95 {sorted(durations)[94]:.2f} ms, "
        f"max {max(durations):.2f} ms",
        flush=True,
    )


def run(base, count):
    os.environ["ELLA_HOME"] = str(base / "profile")
    folder = base / "Bench"
    folder.mkdir()
    subjects = [
        "filter",
        "scope",
        "transformer",
        "oscilloscope",
        "manual",
        "sensor",
        "circuits",
        "component",
    ]
    for i in range(count):
        title = subjects[i % len(subjects)]
        doc = folder / f"{title} {i:05d}.md"
        doc.write_text(
            f"# {title} analysis\nRevision {i} · the {title} transient response was measured "
            f"in run {i + 32}.\n\n## Results\nReading {i} from the {title} fixture at 40 MHz.\n",
            encoding="utf-8",
        )
    with closing(c.connect()) as db:
        c.initialize(db)
        c.add_source(db, folder, True)
        start = time.perf_counter()
        worker.scan(db)
        print(f"Initial index {time.perf_counter() - start:.3f}s", flush=True)
        start = time.perf_counter()
        worker.scan(db)
        print(f"Unchanged scan {time.perf_counter() - start:.3f}s", flush=True)
        assert c.sources(db)[0]["total"] == count
        measure(db, count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=10000)
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), parser.parse_args().count)
