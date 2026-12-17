import json
import sqlite3
import uuid

from tests.conftest import DELIVERY_ID, json_body, signed_headers


def test_dashboard_distinguishes_author_actor_and_unknown(client, pull_request_payload):
    payload = pull_request_payload
    for action, sender in [
        ("opened", {"login": "dev-alice", "type": "User"}),
        ("closed", {"login": "helper[bot]", "type": "Bot"}),
        ("edited", None),
    ]:
        payload.update(action=action, sender=sender)
        body = json_body(payload)
        response = client.post(
            "/webhooks/github", content=body, headers=signed_headers(body, "pull_request")
        )
        assert response.status_code == 202
    assert client.get("/api/events?actor_kind=human").json()["total"] == 1
    query = "?actor_kind=bot&action=closed&pr_author=DEV-ALICE"
    result = client.get("/api/events" + query).json()
    assert result["total"] == 1
    assert result["items"][0]["actor"] == "helper[bot]"
    page = client.get("/dashboard/events" + query).text
    assert "Fechamento" in page and "@helper[bot]" in page and "PR de @dev-alice" in page
    assert "Eventos de PR" in client.get("/dashboard").text


def test_valid_pull_request_webhook_is_queued(client, pull_request_payload):
    body = json_body(pull_request_payload)
    response = client.post(
        "/webhooks/github",
        content=body,
        headers=signed_headers(body, "pull_request", DELIVERY_ID),
    )

    assert response.status_code == 202
    assert response.json() == {"status": "pending", "delivery_id": DELIVERY_ID}


def test_duplicate_delivery_is_accepted_without_a_second_queue_item(
    client,
    pull_request_payload,
):
    body = json_body(pull_request_payload)
    headers = signed_headers(body, "pull_request", DELIVERY_ID)

    first = client.post("/webhooks/github", content=body, headers=headers)
    second = client.post("/webhooks/github", content=body, headers=headers)

    assert first.status_code == 202
    assert second.status_code == 202
    assert second.json()["status"] == "duplicate"


def test_same_signed_body_with_new_delivery_id_is_deduplicated(
    client,
    pull_request_payload,
):
    body = json_body(pull_request_payload)
    first = client.post(
        "/webhooks/github",
        content=body,
        headers=signed_headers(body, "pull_request", DELIVERY_ID),
    )
    replay = client.post(
        "/webhooks/github",
        content=body,
        headers=signed_headers(body, "pull_request", str(uuid.uuid4())),
    )

    assert first.status_code == 202
    assert replay.status_code == 202
    assert replay.json()["status"] == "duplicate"


def test_invalid_signature_is_rejected(client, pull_request_payload):
    body = json_body(pull_request_payload)
    headers = signed_headers(body, "pull_request", DELIVERY_ID)
    headers["X-Hub-Signature-256"] = "sha256=" + "0" * 64

    response = client.post("/webhooks/github", content=body, headers=headers)

    assert response.status_code == 401


def test_malformed_json_with_valid_signature_is_rejected(client):
    body = b'{"repository":'
    response = client.post(
        "/webhooks/github",
        content=body,
        headers=signed_headers(body, "pull_request", DELIVERY_ID),
    )
    assert response.status_code == 400


def test_invalid_delivery_id_is_rejected(client, pull_request_payload):
    body = json_body(pull_request_payload)

    response = client.post(
        "/webhooks/github",
        content=body,
        headers=signed_headers(body, "pull_request", "not-a-uuid"),
    )

    assert response.status_code == 400


def test_repository_outside_allowlist_is_rejected(client, pull_request_payload):
    pull_request_payload["repository"]["full_name"] = "other/repository"
    body = json_body(pull_request_payload)

    response = client.post(
        "/webhooks/github",
        content=body,
        headers=signed_headers(body, "pull_request", DELIVERY_ID),
    )

    assert response.status_code == 403


def test_unsupported_event_is_recorded_as_ignored(client):
    body = json_body({"repository": {"full_name": "healthdevio/projeto-itia-dois"}})

    response = client.post(
        "/webhooks/github",
        content=body,
        headers=signed_headers(body, "push", str(uuid.uuid4())),
    )

    assert response.status_code == 202
    assert response.json()["status"] == "ignored"


def test_oversized_body_is_rejected(app, settings):
    settings.webhook_max_body_bytes = 1024
    payload = {
        "repository": {"full_name": "healthdevio/projeto-itia-dois"},
        "padding": "x" * 1100,
    }
    body = json.dumps(payload).encode()
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        response = client.post(
            "/webhooks/github",
            content=body,
            headers=signed_headers(body, "push", DELIVERY_ID),
        )

    assert response.status_code == 413


def test_database_failure_returns_503(client, pull_request_payload, monkeypatch):
    async def fail_enqueue(*_args: object, **_kwargs: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(client.app.state.queue, "enqueue", fail_enqueue)
    body = json_body(pull_request_payload)

    response = client.post(
        "/webhooks/github",
        content=body,
        headers=signed_headers(body, "pull_request", DELIVERY_ID),
    )

    assert response.status_code == 503


def test_health_endpoints_do_not_require_telegram_reachability(client, monkeypatch):
    monkeypatch.setenv("MONITOR_REVISION", "a" * 40)
    assert client.get("/").status_code == 200
    assert client.get("/health").json() == {"status": "ok"}
    ready = client.get("/health/ready")
    assert ready.headers["x-monitor-revision"] == "a" * 40
    assert ready.headers["cache-control"] == "no-store"
    assert ready.json() == {
        "status": "ready",
        "dependencies": {"sqlite": "ok"},
    }


def test_metrics_endpoint_exposes_queue_and_counters(client, pull_request_payload):
    body = json_body(pull_request_payload)
    client.post(
        "/webhooks/github",
        content=body,
        headers=signed_headers(body, "pull_request", DELIVERY_ID),
    )

    response = client.get("/metrics")

    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    assert "# TYPE queue_events gauge" in response.text
    assert 'queue_events{status="pending"} 1' in response.text
    assert "webhook_accepted_total" in response.text


def test_security_headers_and_request_id_are_applied(client):
    response = client.get("/health")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "X-Request-Id" in response.headers
    assert response.headers["X-Request-Id"]


def test_request_id_from_gateway_is_propagated(client):
    response = client.get("/health", headers={"X-Request-Id": "gateway-abc"})
    assert response.headers["X-Request-Id"] == "gateway-abc"


def test_csp_is_strict_for_api_and_relaxed_for_html(client):
    api_response = client.get("/health")
    assert api_response.headers.get("Content-Security-Policy") == "default-src 'none'"

    docs_response = client.get("/docs")
    assert docs_response.status_code == 200
    html_csp = docs_response.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in html_csp
    assert "frame-ancestors 'none'" in html_csp
