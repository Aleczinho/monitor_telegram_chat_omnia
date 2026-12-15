import asyncio

from fastapi.testclient import TestClient

from app.queue_store import QueueStore
from app.worker import create_worker_app
from tests.conftest import body_digest


def test_worker_http_exposes_health_ready_and_metrics(tmp_path):
    queue = QueueStore(tmp_path / "events.sqlite3")
    asyncio.run(queue.initialize())
    asyncio.run(queue.enqueue("d1", body_digest("x"), "pull_request", "<b>x</b>"))

    with TestClient(create_worker_app(queue)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/health/ready").json()["status"] == "ready"

        response = client.get("/metrics")

        assert response.status_code == 200
        assert 'queue_events{status="pending"} 1' in response.text
        assert response.headers["X-Content-Type-Options"] == "nosniff"
