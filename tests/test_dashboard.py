import base64

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

REPO = "healthdevio/projeto-itia-dois"


def _seed(app, settings):
    """Insert events directly through the queue the app started in lifespan."""
    import asyncio
    import time

    from app.queue_store import QueueStore

    queue: QueueStore = app.state.queue

    async def run():
        await queue.enqueue(
            "d-pr",
            "digest-pr",
            "pull_request",
            "<b>PR</b>",
            "info",
            [{"text": "Abrir PR", "url": f"https://github.com/{REPO}/pull/1"}],
            repository=REPO,
            title="Implementar login",
            action="opened",
            text_plain="PR login",
        )
        await queue.enqueue(
            "d-wf",
            "digest-wf",
            "workflow_run",
            "<b>WF</b>",
            "critical",
            [
                {"text": "Dashboard", "url": "https://old.example/dashboard/events"},
                {"text": "Ver execução", "url": f"https://github.com/{REPO}/actions/runs/1"},
            ],
            repository=REPO,
            title="CI",
            action="completed",
            text_plain="Workflow CI",
        )
        await queue.enqueue(
            "d-ignored",
            "digest-ig",
            "push",
            None,
            "info",
            [],
            repository=REPO,
            title="",
            action="push",
            text_plain="",
        )
        # age one event for the daily chart
        async with queue._connection() as connection:  # noqa: SLF001
            await connection.execute(
                "UPDATE webhook_events SET received_at = ? WHERE delivery_id = ?",
                (time.time() - 3600, "d-wf"),
            )
            await connection.commit()

    asyncio.run(run())


def _client(settings):
    app = create_app(settings)
    client = TestClient(app)
    client.__enter__()
    _seed(app, settings)
    return app, client


def test_overview_page_renders_real_data(settings):
    _app, client = _client(settings)
    try:
        response = client.get("/dashboard")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "Visão geral" in response.text
        assert 'data-metric="events">3</strong>' in response.text
        assert "Implementar login" not in response.text
        assert "Fila de notificações" not in response.text
    finally:
        client.__exit__(None, None, None)


def test_events_page_supports_search(settings):
    _app, client = _client(settings)
    try:
        response = client.get("/dashboard/events", params={"q": "login"})
        assert response.status_code == 200
        assert "Implementar login" in response.text
        assert "CI" not in response.text or "Implementar login" in response.text
    finally:
        client.__exit__(None, None, None)


def test_api_overview_and_events(settings):
    _app, client = _client(settings)
    try:
        overview = client.get("/api/overview").json()
        assert overview["counts"]["pending"] == 2
        assert overview["counts"]["ignored"] == 1
        assert overview["event_types"]["pull_request"] == 1
        assert overview["severities"]["critical"] == 1
        assert overview["repositories"][REPO] == 3

        listing = client.get("/api/events", params={"status": "pending"}).json()
        assert listing["total"] == 2
        titles = {item["title"] for item in listing["items"]}
        assert "Implementar login" in titles

        detail = client.get("/api/events/d-pr").json()
        assert detail["title"] == "Implementar login"
        assert detail["buttons"][0]["text"] == "Abrir PR"
    finally:
        client.__exit__(None, None, None)


def test_workflow_links_and_telegram_menu(settings):
    _app, client = _client(settings)
    try:
        page = client.get("/dashboard/events/d-wf")
        assert page.status_code == 200
        assert "old.example" not in page.text
        assert f"https://github.com/{REPO}/actions/runs/1" in page.text
        assert 'href="https://t.me/ChatOmniaBot"' in page.text
        assert "Adicionar bot" in page.text
    finally:
        client.__exit__(None, None, None)


def test_telegram_menu_username(settings):
    for username in ("@CustomBot", ""):
        settings.telegram_bot_username = Settings(
            _env_file=None, telegram_bot_username=username
        ).telegram_bot_username
        with TestClient(create_app(settings)) as client:
            page = client.get("/dashboard")
            assert page.status_code == 200
            assert ("Adicionar bot" in page.text) == bool(username)
            if username:
                assert 'href="https://t.me/CustomBot"' in page.text


def test_event_detail_page_shows_message(settings):
    _app, client = _client(settings)
    try:
        response = client.get("/dashboard/events/d-pr")
        assert response.status_code == 200
        assert "&lt;b&gt;PR&lt;/b&gt;" in response.text or "<b>PR</b>" in response.text
        assert "Abrir PR" in response.text
    finally:
        client.__exit__(None, None, None)


def test_dashboard_requires_auth_when_configured(tmp_path):
    settings = Settings(
        _env_file=None,
        app_env="test",
        github_webhook_secret="s3cr3t",
        github_repository=REPO,
        telegram_bot_token="1:x",
        telegram_chat_id="-100",
        database_path=tmp_path / "e.sqlite3",
        dashboard_username="admin",
        dashboard_password="secret",
    )
    _app, client = _client(settings)
    try:
        assert client.get("/dashboard").status_code == 401
        assert client.get("/dashboard/notifications").status_code == 401
        assert client.get("/dashboard/repositories").status_code == 401
        assert client.get("/api/overview").status_code == 401

        token = base64.b64encode(b"admin:secret").decode()
        authed = client.get("/dashboard", headers={"Authorization": f"Basic {token}"})
        assert authed.status_code == 200

        wrong = base64.b64encode(b"admin:nope").decode()
        assert (
            client.get("/api/overview", headers={"Authorization": f"Basic {wrong}"}).status_code
            == 401
        )
    finally:
        client.__exit__(None, None, None)


def test_dashboard_can_be_disabled(tmp_path):
    settings = Settings(
        _env_file=None,
        app_env="test",
        github_webhook_secret="s3cr3t",
        github_repository=REPO,
        telegram_bot_token="1:x",
        telegram_chat_id="-100",
        database_path=tmp_path / "e.sqlite3",
        dashboard_enabled=False,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.get("/dashboard").status_code == 404
        assert client.get("/dashboard/notifications").status_code == 404
        assert client.get("/dashboard/repositories").status_code == 404
        assert client.get("/api/overview").status_code == 404
