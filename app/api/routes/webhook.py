import hashlib
import json
import logging
import re
import sqlite3

import aiosqlite
from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from app.config import Settings
from app.formatting import strip_html
from app.handlers import build_notification, extract_title
from app.metrics import metrics
from app.models import GitHubPayload
from app.queue_store import QueueStore
from app.security import normalize_delivery_id, verify_github_signature

logger = logging.getLogger(__name__)
router = APIRouter()
_EVENT_PATTERN = re.compile(r"[a-z_]{1,64}\Z")


async def _repository_allowed(queue: QueueStore, settings: Settings, full_name: str) -> bool:
    """Allowlist = the configured repository plus enabled rows in ``repositories``."""
    if full_name == settings.github_repository.casefold():
        return True
    repos = await queue.list_repositories()
    return any(r["full_name"] == full_name and r["enabled"] for r in repos)


async def _read_limited_body(request: Request, limit: int) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_length = int(content_length)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid Content-Length") from exc
        if declared_length < 0:
            raise HTTPException(status_code=400, detail="Invalid Content-Length")
        if declared_length > limit:
            raise HTTPException(status_code=413, detail="Webhook payload is too large")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(status_code=413, detail="Webhook payload is too large")
        body.extend(chunk)
    return bytes(body)


@router.post("/webhooks/github", status_code=202)
async def receive_github_webhook(request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    queue: QueueStore = request.app.state.queue
    body = await _read_limited_body(request, settings.webhook_max_body_bytes)
    signature = request.headers.get("x-hub-signature-256")
    if not verify_github_signature(settings.require_webhook_secret(), signature, body):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    event_type = request.headers.get("x-github-event", "")
    if not _EVENT_PATTERN.fullmatch(event_type):
        raise HTTPException(status_code=400, detail="Missing or invalid event type")

    delivery_id = normalize_delivery_id(request.headers.get("x-github-delivery"))
    if delivery_id is None:
        raise HTTPException(status_code=400, detail="Missing or invalid delivery ID")

    try:
        raw_payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc
    if not isinstance(raw_payload, dict):
        raise HTTPException(status_code=400, detail="Webhook payload must be a JSON object")

    try:
        payload = GitHubPayload.model_validate(raw_payload)
    except ValidationError as exc:
        logger.warning(
            "webhook_payload_invalid",
            extra={"delivery_id": delivery_id, "event_type": event_type},
        )
        raise HTTPException(status_code=400, detail="Invalid webhook payload") from exc

    requested_repo = payload.repository.full_name.casefold()
    allowed = await _repository_allowed(queue, settings, requested_repo)
    if not allowed:
        logger.warning(
            "webhook_repository_rejected",
            extra={"delivery_id": delivery_id, "event_type": event_type},
        )
        raise HTTPException(status_code=403, detail="Repository is not allowed")

    pr = payload.pull_request
    actor = payload.sender
    action = payload.action or ""
    if event_type == "pull_request" and pr:
        if action == "opened":
            actor = actor or pr.user
        elif action == "closed" and pr.merged:
            action = "merged"
            actor = pr.merged_by or actor
    notification = build_notification(event_type, payload, settings.dashboard_public_url)
    message = notification.text if notification is not None else None
    severity = notification.severity if notification is not None else "info"
    buttons = (
        [b.model_dump(mode="json") for b in notification.buttons]
        if notification is not None
        else None
    )
    try:
        result = await queue.enqueue(
            delivery_id,
            hashlib.sha256(body).hexdigest(),
            event_type,
            message,
            severity,
            buttons,
            repository=payload.repository.full_name,
            title=extract_title(payload),
            action=action,
            pr_author=pr.user.login if pr and pr.user else "",
            actor=actor.login if actor else "",
            actor_is_bot=bool(
                actor and ((actor.type or "").lower() == "bot" or actor.login.endswith("[bot]"))
            ),
            text_plain=strip_html(message) if message is not None else "",
        )
    except (aiosqlite.Error, OSError, sqlite3.Error) as exc:
        metrics.inc("webhook_errored_total", error=type(exc).__name__)
        logger.error(
            "webhook_queue_unavailable",
            extra={
                "delivery_id": delivery_id,
                "event_type": event_type,
                "error_type": type(exc).__name__,
            },
        )
        raise HTTPException(status_code=503, detail="Event queue unavailable") from exc

    if not result.inserted:
        metrics.inc("webhook_duplicated_total")
        logger.info(
            "webhook_duplicate",
            extra={
                "delivery_id": delivery_id,
                "event_type": event_type,
                "status": "duplicate",
            },
        )
        return {"status": "duplicate", "delivery_id": delivery_id}

    metrics.inc("webhook_accepted_total", event_type=event_type, status=result.status)
    logger.info(
        "webhook_accepted",
        extra={
            "delivery_id": delivery_id,
            "event_type": event_type,
            "status": result.status,
        },
    )
    return {"status": result.status, "delivery_id": delivery_id}
