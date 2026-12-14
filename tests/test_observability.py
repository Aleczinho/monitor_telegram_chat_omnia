import pytest

from app.metrics import Metrics
from app.observability import render_metrics
from app.queue_store import QueueStore
from tests.conftest import body_digest


def test_metrics_render_prometheus_text_format():
    registry = Metrics()
    registry.inc("webhook_accepted_total", event_type="pull_request", status="pending")
    registry.inc("webhook_accepted_total", event_type="pull_request", status="pending")

    rendered = registry.render()

    assert "# TYPE webhook_accepted_total counter" in rendered
    assert 'webhook_accepted_total{event_type="pull_request",status="pending"} 2.0' in rendered


def test_metrics_label_values_are_escaped():
    registry = Metrics()
    registry.inc("x_total", note='quote " and \\ backslash')

    rendered = registry.render()

    assert 'note="quote \\" and \\\\ backslash"' in rendered


@pytest.mark.asyncio
async def test_render_metrics_includes_queue_gauges(tmp_path):
    queue = QueueStore(tmp_path / "events.sqlite3")
    await queue.initialize()
    await queue.enqueue("d1", body_digest("a"), "pull_request", "<b>x</b>")
    await queue.enqueue("d2", body_digest("b"), "push", None)

    body = await render_metrics(queue)

    assert "# TYPE queue_events gauge" in body
    assert 'queue_events{status="pending"} 1' in body
    assert 'queue_events{status="ignored"} 1' in body
    assert 'queue_events{status="sent"} 0' in body
    assert "queue_oldest_pending_age_seconds" in body
