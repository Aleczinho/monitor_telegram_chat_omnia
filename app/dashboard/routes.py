"""Dashboard routes: HTML pages and a small JSON API over the queue."""

from __future__ import annotations

import time
import unicodedata
from hashlib import sha256
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates

from app import __version__
from app.config import Settings
from app.dashboard import auth, presenters
from app.formatting import strip_html
from app.queue_store import QueueStore

_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
_ASSETS_DIR = _TEMPLATES_DIR.parent / "static" / "dashboard"
# Compute once per process so cached files are reused only while their contents match.
_ASSET_URLS = {
    path.name: f"/dashboard/assets/{path.name}?v={sha256(path.read_bytes()).hexdigest()[:16]}"
    for path in _ASSETS_DIR.iterdir()
    if path.is_file() and path.suffix in {".css", ".js", ".svg"}
}
templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))
templates.env.globals.update(
    assets=_ASSET_URLS,
    actions={
        "opened": "Abertura",
        "reopened": "Reabertura",
        "closed": "Fechamento",
        "merged": "Merge",
        "synchronize": "Novos commits",
        "edited": "Edição",
        "ready_for_review": "Pronta para revisão",
        "converted_to_draft": "Rascunho",
        "submitted": "Revisão enviada",
        "created": "Criação",
        "completed": "Conclusão",
    },
    event_label=presenters.event_label,
    dependency_update=presenters.dependency_update,
    event_icon=presenters.event_icon,
    relative_time=presenters.relative_time,
    format_datetime=presenters.format_datetime,
    app_version=__version__,
)
templates.env.filters["severity_rank"] = presenters.severity_rank

router = APIRouter(prefix="/dashboard", tags=["dashboard"])
api_router = APIRouter(prefix="/api", tags=["dashboard-api"])

_VALID_STATUS = {"pending", "processing", "sent", "ignored", "failed"}
_VALID_SEVERITY = {"low", "info", "high", "critical"}


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _queue(request: Request) -> QueueStore:
    return request.app.state.queue


def _clip(value: object, limit: int = 200) -> str:
    text = " ".join(str(value if value is not None else "").split())
    return text[:limit]


def _clean_search(value: str | None) -> str | None:
    if not value:
        return None
    value = unicodedata.normalize("NFKC", value).strip()
    return value[:120] or None


def _unauthorized() -> Response:
    return auth.challenge_response()


def _authorized(request: Request) -> bool:
    settings = _settings(request)
    result = auth.check_basic(settings, request.headers.get("authorization"))
    return result.valid


def _event_view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "delivery_id": row["delivery_id"],
        "event_type": row["event_type"],
        "status": row["status"],
        "severity": row.get("severity", "info"),
        "repository": row.get("repository", ""),
        "title": _clip(row.get("title", ""), 160),
        "action": row.get("action", ""),
        "actor": row.get("actor", ""),
        "pr_author": row.get("pr_author", ""),
        "actor_is_bot": bool(row.get("actor_is_bot", False)),
        "received_at": row.get("received_at"),
        "sent_at": row.get("sent_at"),
        "attempts": row.get("attempts", 0),
        "last_error": row.get("last_error"),
    }


def _parse_int(value: str | None, default: int, low: int, high: int) -> int:
    try:
        parsed = int(value) if value is not None else default
    except (TypeError, ValueError):
        return default
    return max(low, min(high, parsed))


# ----------------------------------------------------------------------
# HTML pages
# ----------------------------------------------------------------------
@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def overview(request: Request) -> Response:
    settings = _settings(request)
    if not settings.dashboard_enabled:
        return JSONResponse(status_code=404, content={"detail": "Dashboard disabled"})
    if not _authorized(request):
        return _unauthorized()

    queue = _queue(request)
    event_types = await queue.event_type_counts()
    severities = await queue.severity_counts()
    daily = await queue.daily_counts(days=14)
    max_daily = max((d["count"] for d in daily), default=0) or 1
    kpis = {
        "repositories": len(await queue.repository_counts()),
        "events_today": daily[-1]["count"] if daily else 0,
        "alerts": severities.get("critical", 0) + severities.get("high", 0),
        "total_events": sum(event_types.values()),
        "pull_requests": event_types.get("pull_request", 0),
    }

    response = templates.TemplateResponse(
        request,
        "dashboard/overview.html",
        {
            "active": "overview",
            "kpis": kpis,
            "event_types": event_types,
            "severities": severities,
            "daily": daily,
            "max_daily": max_daily,
        },
    )
    if settings.dashboard_auth_required():
        response.set_cookie(
            auth.COOKIE_NAME,
            auth.issue_token(settings),
            httponly=True,
            samesite="strict",
            secure=settings.app_env == "production",
            max_age=3600,
        )
    return response


@router.get("/notifications", response_class=HTMLResponse)
async def notifications_page(
    request: Request, status: str | None = None, page: str | None = None
) -> Response:
    settings = _settings(request)
    if not settings.dashboard_enabled:
        return JSONResponse(status_code=404, content={"detail": "Dashboard disabled"})
    if not _authorized(request):
        return _unauthorized()

    queue = _queue(request)
    selected = status if status in _VALID_STATUS - {"ignored"} else None
    size = settings.dashboard_page_size
    number = _parse_int(page, 1, 1, 10_000)
    rows, total = await queue.list_events(
        notifications_only=True, status=selected, limit=size, offset=(number - 1) * size
    )
    counts = await queue.counts()
    counts.pop("ignored", None)
    age = await queue.oldest_pending_age_seconds()
    return templates.TemplateResponse(
        request,
        "dashboard/notifications.html",
        {
            "active": "send",
            "notifications": [
                {**_event_view(row), "message": strip_html(str(row["message_html"]))}
                for row in rows
            ],
            "counts": counts,
            "oldest": presenters.relative_time(time.time() - age) if age else None,
            "selected": selected,
            "page": number,
            "pages": max(1, (total + size - 1) // size),
        },
    )


@router.get("/repositories", response_class=HTMLResponse)
async def repositories_page(request: Request) -> Response:
    settings = _settings(request)
    if not settings.dashboard_enabled:
        return JSONResponse(status_code=404, content={"detail": "Dashboard disabled"})
    if not _authorized(request):
        return _unauthorized()

    queue = _queue(request)
    primary = settings.github_repository
    repositories = {primary.casefold(): (primary, "Principal")}
    for row in await queue.list_repositories():
        name = str(row["full_name"])
        repositories.setdefault(
            name.casefold(), (name, "Autorizado" if row["enabled"] else "Desativado")
        )
    totals: dict[str, int] = {}
    for name, count in (await queue.repository_counts()).items():
        key = name.casefold()
        repositories.setdefault(key, (name, "Somente histórico"))
        totals[key] = totals.get(key, 0) + count

    return templates.TemplateResponse(
        request,
        "dashboard/repositories.html",
        {
            "active": "repo",
            "repositories": [
                (name, state, totals.get(key, 0)) for key, (name, state) in repositories.items()
            ],
        },
    )


@router.get("/events", response_class=HTMLResponse)
async def events_page(
    request: Request,
    status: str | None = None,
    event_type: str | None = None,
    severity: str | None = None,
    q: str | None = None,
    page: str | None = None,
    repository: str | None = None,
    actor: str | None = None,
    actor_kind: str | None = None,
    action: str | None = None,
    pr_author: str | None = None,
) -> Response:
    settings = _settings(request)
    if not settings.dashboard_enabled:
        return JSONResponse(status_code=404, content={"detail": "Dashboard disabled"})
    if not _authorized(request):
        return _unauthorized()

    queue = _queue(request)
    page_size = settings.dashboard_page_size
    current_page = _parse_int(page, 1, 1, 10_000)
    status_filter = status if status in _VALID_STATUS else None
    severity_filter = severity if severity in _VALID_SEVERITY else None
    type_filter = event_type if event_type else None
    search = _clean_search(q)
    actor_filter = _clean_search(actor)
    bot_filter = True if actor_kind == "bot" else False if actor_kind == "human" else None

    rows, total = await queue.list_events(
        limit=page_size,
        offset=(current_page - 1) * page_size,
        status=status_filter,
        event_type=type_filter,
        severity=severity_filter,
        search=search,
        repository=repository or None,
        actor=actor_filter,
        actor_is_bot=bot_filter,
        action=action,
        pr_author=_clean_search(pr_author),
    )
    pages = max(1, (total + page_size - 1) // page_size)
    filter_values = {
        "status": status_filter or "",
        "event_type": type_filter or "",
        "severity": severity_filter or "",
        "repository": repository or "",
        "q": search or "",
        "actor": actor_filter or "",
        "actor_kind": actor_kind or "",
        "action": action or "",
        "pr_author": _clean_search(pr_author) or "",
    }

    return templates.TemplateResponse(
        request,
        "dashboard/events.html",
        {
            "active": "events",
            "events": [_event_view(r) for r in rows],
            "total": total,
            "page": current_page,
            "pages": pages,
            "page_size": page_size,
            "filters": filter_values,
            "pagination_filters": {key: value for key, value in filter_values.items() if value},
            "event_type_options": sorted((await queue.event_type_counts()).keys()),
        },
    )


@router.get("/events/{delivery_id}", response_class=HTMLResponse)
async def event_detail(request: Request, delivery_id: str) -> Response:
    settings = _settings(request)
    if not settings.dashboard_enabled:
        return JSONResponse(status_code=404, content={"detail": "Dashboard disabled"})
    if not _authorized(request):
        return _unauthorized()

    event = await _queue(request).get_event(delivery_id)
    if event is None:
        return templates.TemplateResponse(
            request,
            "dashboard/event_detail.html",
            {"active": "events", "event": None},
            status_code=404,
        )
    return templates.TemplateResponse(
        request,
        "dashboard/event_detail.html",
        {"active": "events", "event": event},
    )


# ----------------------------------------------------------------------
# JSON API (useful for the dashboard's own JS or programmatic clients)
# ----------------------------------------------------------------------
@api_router.get("/overview")
async def api_overview(request: Request) -> Response:
    settings = _settings(request)
    if not settings.dashboard_enabled:
        return JSONResponse(status_code=404, content={"detail": "Dashboard disabled"})
    if not _authorized(request):
        return _unauthorized()

    queue = _queue(request)
    return JSONResponse(
        {
            "counts": await queue.counts(),
            "event_types": await queue.event_type_counts(),
            "severities": await queue.severity_counts(),
            "repositories": await queue.repository_counts(),
            "daily": await queue.daily_counts(days=14),
            "oldest_pending_age_seconds": round(await queue.oldest_pending_age_seconds(), 1),
        }
    )


@api_router.get("/events")
async def api_events(
    request: Request,
    status: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    q: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    actor_kind: str | None = Query(default=None),
    action: str | None = None,
    pr_author: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> Response:
    settings = _settings(request)
    if not settings.dashboard_enabled:
        return JSONResponse(status_code=404, content={"detail": "Dashboard disabled"})
    if not _authorized(request):
        return _unauthorized()

    queue = _queue(request)
    rows, total = await queue.list_events(
        limit=limit,
        offset=offset,
        status=status if status in _VALID_STATUS else None,
        event_type=event_type,
        severity=severity if severity in _VALID_SEVERITY else None,
        search=_clean_search(q),
        actor=_clean_search(actor),
        action=action,
        pr_author=_clean_search(pr_author),
        actor_is_bot=True if actor_kind == "bot" else False if actor_kind == "human" else None,
    )
    return JSONResponse(
        {"total": total, "limit": limit, "offset": offset, "items": [_event_view(r) for r in rows]}
    )


@api_router.get("/events/{delivery_id}")
async def api_event_detail(request: Request, delivery_id: str) -> Response:
    settings = _settings(request)
    if not settings.dashboard_enabled:
        return JSONResponse(status_code=404, content={"detail": "Dashboard disabled"})
    if not _authorized(request):
        return _unauthorized()
    event = await _queue(request).get_event(delivery_id)
    if event is None:
        return JSONResponse(status_code=404, content={"detail": "Event not found"})
    return JSONResponse(event)
