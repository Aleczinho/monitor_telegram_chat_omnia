"""Presentation helpers used by dashboard templates (kept out of templates)."""

from __future__ import annotations

from datetime import UTC, datetime

EVENT_LABELS = {
    "pull_request": "Pull Request",
    "pull_request_review": "Revisão de PR",
    "issue_comment": "Comentário",
    "workflow_run": "Workflow",
    "push": "Push",
}

EVENT_ICONS = {
    "pull_request": "🔀",
    "pull_request_review": "👀",
    "issue_comment": "💬",
    "workflow_run": "⚙️",
    "push": "📤",
}

_SEVERITY_RANK = {"critical": 0, "high": 1, "info": 2, "low": 3}


def event_label(event_type: str) -> str:
    return EVENT_LABELS.get(event_type, event_type.replace("_", " ").title())


def event_icon(event_type: str) -> str:
    return EVENT_ICONS.get(event_type, "📌")


def relative_time(epoch: float | None, now: float | None = None) -> str:
    if not epoch:
        return "—"
    current = now if now is not None else datetime.now(UTC).timestamp()
    delta = current - epoch
    if delta < 60:
        return "agora"
    if delta < 3600:
        return f"há {int(delta // 60)} min"
    if delta < 86400:
        return f"há {int(delta // 3600)} h"
    return f"há {int(delta // 86400)} d"


def format_datetime(epoch: float | None) -> str:
    if not epoch:
        return "—"
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%d %H:%M UTC")


def severity_rank(severity: str | None) -> int:
    return _SEVERITY_RANK.get((severity or "info").lower(), 2)
