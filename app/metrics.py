"""In-process metrics with a Prometheus text exposition renderer.

The counters live in the process that owns them. API counters track webhook
handling; the worker exposes its own process on a separate endpoint when the
worker HTTP mode is enabled. Gauges for the queue are read from SQLite at
scrape time so they are always consistent with persisted state.
"""

from __future__ import annotations

import threading
from collections import defaultdict


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class Metrics:
    """Thread-safe counter registry.

    Keys are ``(name, frozenset(labels.items()))`` so concurrent increments from
    different threads/tasks never corrupt the dict.
    """

    def __init__(self) -> None:
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._lock = threading.Lock()

    def inc(self, name: str, value: float = 1.0, **labels: str) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            self._counters[key] += value

    def snapshot(self) -> dict[tuple[str, tuple[tuple[str, str], ...]], float]:
        with self._lock:
            return dict(self._counters)

    def render(self) -> str:
        """Render counters in Prometheus text exposition format."""
        lines: list[str] = []
        grouped: dict[str, list[tuple[tuple[tuple[str, str], ...], float]]] = defaultdict(list)
        for (name, labels), value in self.snapshot().items():
            grouped[name].append((labels, value))

        for name in sorted(grouped):
            lines.append(f"# TYPE {name} counter")
            for labels, value in sorted(grouped[name]):
                if labels:
                    rendered = ",".join(f'{k}="{_escape_label(v)}"' for k, v in labels)
                    lines.append(f"{name}{{{rendered}}} {value}")
                else:
                    lines.append(f"{name} {value}")
        return "\n".join(lines) + ("\n" if lines else "")


metrics = Metrics()
