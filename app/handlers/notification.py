"""Build rich notifications (text + severity + inline buttons) from webhooks.

``format_event`` keeps returning plain HTML text for backwards compatibility and
for the existing tests. This module layers severity classification and inline
keyboard buttons on top without changing those handlers.
"""

from __future__ import annotations

from urllib.parse import quote, urlsplit

from app.handlers.dependabot import dependabot_severity, is_dependabot
from app.handlers.dispatcher import format_event
from app.models import GitHubPayload, InlineButton, Notification, Severity

_MAX_BUTTONS = 4


def _is_dashboard_url(value: object | None) -> bool:
    if value is None:
        return False
    parsed = urlsplit(str(value))
    return (
        parsed.scheme in {"http", "https"}
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
    )


def _dashboard_button(text: str, url: object | None, *, limit: int = 28) -> InlineButton | None:
    if not _is_dashboard_url(url):
        return None
    return InlineButton(text=text[:limit], url=url)  # type: ignore[arg-type]


def _is_github_url(value: object | None) -> bool:
    if value is None:
        return False
    parsed = urlsplit(str(value))
    return (
        parsed.scheme == "https"
        and parsed.hostname == "github.com"
        and parsed.username is None
        and parsed.password is None
        and parsed.port in (None, 443)
    )


def _button(text: str, url: object | None, *, limit: int = 28) -> InlineButton | None:
    if not _is_github_url(url):
        return None
    return InlineButton(text=text[:limit], url=url)  # type: ignore[arg-type]


def _repository_url(payload: GitHubPayload) -> str:
    return f"https://github.com/{payload.repository.full_name}"


def classify_severity(event_type: str, payload: GitHubPayload) -> Severity:
    action = (payload.action or "").lower()

    if event_type == "pull_request":
        pull_request = payload.pull_request
        if is_dependabot(payload):
            severity = dependabot_severity(payload)
            return severity  # type: ignore[return-value]
        if action == "closed" and pull_request is not None and not pull_request.merged:
            return "high"
        if action == "closed" and pull_request is not None and pull_request.merged:
            return "info"
        return "info"

    if event_type == "pull_request_review":
        review = payload.review
        state = ""
        if action == "submitted" and review is not None:
            state = review.state.lower()
        if action == "dismissed":
            return "high"
        if state == "changes_requested":
            return "high"
        if state == "approved":
            return "info"
        return "low"

    if event_type == "workflow_run":
        workflow_run = payload.workflow_run
        conclusion = (workflow_run.conclusion or "").lower() if workflow_run is not None else ""
        if action == "completed":
            if conclusion in {"failure", "timed_out", "startup_failure", "action_required"}:
                return "critical"
            if conclusion == "cancelled":
                return "high"
            if conclusion in {"neutral", "skipped", "stale"}:
                return "low"
            return "info"
        return "low"

    if event_type == "issue_comment":
        return "low"

    return "info"


def _dashboard_url(event_type: str, payload: GitHubPayload, base: str | None) -> str | None:
    """Deep link into the dashboard for this event, when a base URL is configured."""
    if base is None:
        return None
    base = base.rstrip("/")
    search: dict[str, str] = {}
    title = extract_title(payload)
    if title:
        search["q"] = title
    if event_type in {"pull_request", "pull_request_review", "issue_comment", "workflow_run"}:
        search["event_type"] = event_type
    query = "&".join(f"{k}={quote(str(v))}" for k, v in search.items())
    return f"{base}/dashboard/events?{query}" if query else f"{base}/dashboard/events"


def _build_buttons(
    event_type: str,
    payload: GitHubPayload,
    dashboard_base: str | None = None,
) -> list[InlineButton]:
    buttons: list[InlineButton] = []
    repo_button = _button("Ver repositório", _repository_url(payload))
    if repo_button is not None:
        buttons.append(repo_button)

    primary_url: object | None = None
    primary_label = "Abrir PR"
    if payload.pull_request is not None:
        primary_url = payload.pull_request.html_url
    elif payload.review is not None and payload.review.html_url is not None:
        primary_url = payload.review.html_url
        primary_label = "Ver revisão"
    elif payload.workflow_run is not None:
        primary_url = payload.workflow_run.html_url
        primary_label = "Ver execução"
    elif payload.comment is not None and payload.comment.html_url is not None:
        primary_url = payload.comment.html_url
        primary_label = "Ver comentário"

    primary = _button(primary_label, primary_url)
    if primary is not None:
        buttons.insert(0, primary)

    # Dashboard deep-link button (uses localhost by default; swap the env var
    # DASHBOARD_PUBLIC_URL for the real domain when available).
    dashboard = _dashboard_url(event_type, payload, dashboard_base)
    if dashboard is not None:
        dash_button = _dashboard_button("📊 Dashboard", dashboard)
        if dash_button is not None:
            buttons.insert(0, dash_button)

    return buttons[:_MAX_BUTTONS]


def extract_title(payload: GitHubPayload) -> str:
    """Short human-readable subject for the activity feed / dashboard."""
    if payload.pull_request is not None:
        return payload.pull_request.title
    if payload.issue is not None:
        return payload.issue.title
    if payload.workflow_run is not None:
        return payload.workflow_run.name
    return ""


def build_notification(
    event_type: str,
    payload: GitHubPayload,
    dashboard_base: str | None = None,
) -> Notification | None:
    text = format_event(event_type, payload)
    if text is None:
        return None
    return Notification(
        text=text,
        severity=classify_severity(event_type, payload),
        buttons=_build_buttons(event_type, payload, dashboard_base),
    )
