"""Shared observability helpers: Prometheus text rendering with queue gauges."""

from __future__ import annotations

from app.metrics import Metrics, metrics
from app.queue_store import QueueStore

_STATUSES = ("pending", "processing", "sent", "ignored", "failed")


async def render_metrics(
    queue: QueueStore,
    process_metrics: Metrics | None = None,
) -> str:
    counts = await queue.counts()
    oldest = await queue.oldest_pending_age_seconds()

    lines: list[str] = ["# TYPE queue_events gauge"]
    for status in _STATUSES:
        lines.append(f'queue_events{{status="{status}"}} {int(counts.get(status, 0))}')
    lines.append("# TYPE queue_oldest_pending_age_seconds gauge")
    lines.append(f"queue_oldest_pending_age_seconds {oldest:.3f}")

    process_text = (process_metrics or metrics).render().rstrip("\n")
    if process_text:
        lines.append(process_text)
    return "\n".join(lines) + "\n"
