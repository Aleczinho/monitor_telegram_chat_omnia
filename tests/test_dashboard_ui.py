"""Regression coverage for the server-rendered dashboard."""

import asyncio
import hashlib
from xml.etree import ElementTree

from app.dashboard.presenters import dependency_update


def test_dashboard_assets_and_empty_chart(client):
    response = client.get("/dashboard")
    assert "script-src 'unsafe-inline'" not in response.headers["content-security-policy"]
    assert "https://fonts" not in response.text
    assert response.text.count('data-count="0"') == 14
    assert response.text.count('style="height:0.0%"') == 14
    assert "Nenhum evento recebido ainda" in response.text
    for asset in (
        "liquid.css",
        "dashboard.js",
        "appearance.js",
        "omnia.svg",
        "favicon.svg",
        "aurora.svg",
    ):
        path = "/dashboard/assets/" + asset
        digest = hashlib.sha256(client.get(path).content).hexdigest()[:16]
        url = f"{path}?v={digest}"
        assert url in response.text
        resource = client.get(url)
        assert resource.status_code == 200
        if asset.endswith(".svg"):
            ElementTree.fromstring(resource.content)


def test_dependency_filter_and_chart(app, client):
    asyncio.run(
        app.state.queue.enqueue(
            "version-change",
            "digest",
            "pull_request",
            "<b>DEPENDABOT</b>",
            "low",
            [],
            repository="org/project",
            title="chore(deps): bump fastapi from 0.115.0 to 0.115.5",
            text_plain="DEPENDABOT",
        )
    )
    overview = client.get("/dashboard").text
    assert overview.count('data-count="1"') == 1
    assert 'style="height:100.0%"' in overview
    page = client.get("/dashboard/events?event_type=pull_request&q=dependabot").text
    assert "<h1>Dependabot</h1>" in page
    assert "<code>0.115.0</code> → <code>0.115.5</code>" in page
    assert "<small>patch</small>" in page
    assert "version-change" in page
    assert "version-change" not in client.get("/dashboard/events?status=failed").text
    assert dependency_update("Update dependencies") is None


def test_event_not_found_uses_dashboard(client):
    response = client.get("/dashboard/events/nonexistent")
    assert response.status_code == 404
    assert "Evento não encontrado" in response.text
    assert 'href="/dashboard/events"' in response.text


def test_pagination_encodes_search_terms(app, client):
    app.state.settings.dashboard_page_size = 5

    async def insert():
        for i in range(6):
            await app.state.queue.enqueue(
                f"page-{i}",
                f"digest-{i}",
                "pull_request",
                "<b>PR</b>",
                "info",
                [],
                title="C++ & CI",
            )

    asyncio.run(insert())
    response = client.get("/dashboard/events", params={"q": "C++ & CI"})
    assert "q=C%2B%2B+%26+CI&amp;page=2" in response.text
    page = client.get("/dashboard/events?q=C%2B%2B+%26+CI&page=2")
    assert "2 de 2" in page.text
    assert "C++ &amp; CI" in page.text


def test_notifications_only_show_telegram_deliveries(app, client):
    queue = app.state.queue

    async def seed():
        await queue.enqueue("one", "first", "push", "<b>Mensagem de teste</b>")
        await queue.enqueue("two", "second", "push", None, title="Sem envio")

    asyncio.run(seed())
    page = client.get("/dashboard/notifications").text
    assert 'href="/dashboard/notifications" aria-current="page"' in page
    assert "Mensagem de teste" in page
    assert "Sem envio" not in page
    assert "Atividade diária" not in page
    assert "Mensagem de teste" not in client.get("/dashboard/notifications?status=sent").text
    assert "Mensagem de teste" in client.get("/dashboard/notifications?status=pending").text
    assert "Mensagem de teste" not in client.get("/dashboard/events").text
    assert "Sem envio" in client.get("/dashboard/events").text


def test_repository_sources_and_exact_history(app, client):
    queue = app.state.queue

    async def seed():
        await queue.upsert_repository("org/demo")
        await queue.upsert_repository("org/disabled", enabled=False)
        await queue.enqueue("first", "first", "push", None, repository="org/demo", title="Alpha")
        await queue.enqueue("next", "next", "push", None, repository="org/demo2", title="Beta")

    asyncio.run(seed())
    page = client.get("/dashboard/repositories").text
    assert 'href="/dashboard/repositories" aria-current="page"' in page
    assert app.state.settings.github_repository in page
    assert "org/demo" in page and "Autorizado" in page
    assert "org/disabled" in page and "Desativado" in page
    assert "Somente histórico" in page
    assert "Atividade diária" not in page
    history = client.get("/dashboard/events?repository=ORG/demo").text
    assert "Alpha" in history and "Beta" not in history
