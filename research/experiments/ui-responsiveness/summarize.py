"""Summarize visible changes, deadlines, and final settle time from scrub.py."""

import csv
import json
import sys
from itertools import pairwise
from pathlib import Path


def summarize(path):
    events = json.loads(path.read_text())
    phases = [i for i, (_, kind, _) in enumerate(events) if kind == "phase"]
    assert [events[i][2] for i in phases] in (
        ["adjacent", "forward", "reverse", "end"],
        ["forward", "end"],
    )
    startup = events[: phases[0]]
    mapped = next(t for t, kind, _ in startup if kind == "map")
    first = next(t for t, kind, n in startup if kind == "paint" and n == 0)
    tiles = [t for t, kind, _ in events if kind == "tile"]
    assert len(tiles) == 9
    ninth = max(tiles)
    for i, j in pairwise(phases):
        phase = events[i:j]
        actions = [(t, n) for t, kind, n in phase if kind == "input"]
        paints = [(t, n) for t, kind, n in phase if kind == "paint" and n is not None]
        start, end = actions[0][0], actions[-1][0]
        # Count a fresh matching paint, never a stale marker that happens to match.
        delays = []
        for (t, n), (deadline, _) in pairwise(actions):
            delays.extend(
                [p - t for p, f in paints if t <= p < deadline and f == n][:1]
            )
        final = next(
            (p - end for p, f in paints if p >= end and f == actions[-1][1]), None
        )
        times = [start, *(t for t, _ in paints)]
        yield [
            path.stem,
            mapped,
            first,
            ninth,
            phase[0][2],
            len(actions),
            len(delays),
            sum(t <= 16.67 for t in delays),
            round(final, 2) if final is not None else "held",
            round(max((b - a for a, b in pairwise(times)), default=0), 2),
            " ".join(str(n) for _, n in paints),
        ]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout)
    writer.writerow(
        [
            "trace",
            "map_ms",
            "first_ms",
            "nine_tiles_ms",
            "phase",
            "inputs",
            "before_next",
            "within_16.67",
            "last_ms",
            "max_gap_ms",
            "painted",
        ]
    )
    for arg in sys.argv[1:]:
        writer.writerows(summarize(Path(arg)))
