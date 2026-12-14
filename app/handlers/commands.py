"""Telegram Bot commands (roadmap Task 04/06).

Parses user messages starting with '/' and dispatches them to command handlers.
"""

from __future__ import annotations

from app.models import GitHubPayload
from app.queue_store import QueueStore


async def handle_command(
    text: str,
    queue: QueueStore,
    payload: GitHubPayload | None = None,
) -> str | None:
    parts = text.split()
    if not parts:
        return None
    cmd = parts[0].lower()

    if cmd == "/start":
        return "👋 Bem-vindo ao Omnia Monitor. Estou pronto para notificar eventos do GitHub."
    if cmd == "/help":
        return "/repos - Repositórios monitorados\n/status - Estado do monitoramento"
    if cmd == "/repos":
        repos = await queue.list_repositories()
        if not repos:
            return "Monitorando repositório padrão do sistema."
        return "\n".join([r["full_name"] for r in repos])
    if cmd == "/status":
        counts = await queue.counts()
        return f"Status: {counts.get('pending', 0)} pendentes, {counts.get('sent', 0)} enviados."
    return None
