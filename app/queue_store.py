import asyncio
import datetime
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import aiosqlite

QueueStatus = Literal["pending", "processing", "sent", "ignored", "failed"]
_RETENTION_DEFAULT = 90


@dataclass(frozen=True, slots=True)
class QueueItem:
    delivery_id: str
    event_type: str
    message_html: str
    attempts: int
    severity: str = "info"
    buttons: list[dict[str, str]] = field(default_factory=list)
    repository: str = ""
    title: str = ""


@dataclass(frozen=True, slots=True)
class EnqueueResult:
    inserted: bool
    status: QueueStatus


class QueueStore:
    def __init__(self, path: Path, retention_days: int = 90) -> None:
        self.path = path
        self.retention_days = retention_days

    @asynccontextmanager
    async def _connection(self) -> AsyncIterator[aiosqlite.Connection]:
        connection = await aiosqlite.connect(str(self.path), timeout=5.0)
        connection.row_factory = aiosqlite.Row
        await connection.execute("PRAGMA busy_timeout = 5000")
        try:
            yield connection
        finally:
            await connection.close()

    async def initialize(self) -> None:
        await asyncio.to_thread(self.path.parent.mkdir, parents=True, exist_ok=True)
        async with self._connection() as connection:
            await connection.execute("PRAGMA journal_mode = WAL")
            await connection.execute("PRAGMA foreign_keys = ON")
            await connection.execute("PRAGMA user_version = 1")
            await connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS webhook_events (
                    delivery_id TEXT PRIMARY KEY,
                    body_digest TEXT NOT NULL UNIQUE,
                    event_type TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (
                        status IN ('pending', 'processing', 'sent', 'ignored', 'failed')
                    ),
                    message_html TEXT,
                    severity TEXT NOT NULL DEFAULT 'info',
                    buttons TEXT NOT NULL DEFAULT '[]',
                    repository TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    action TEXT NOT NULL DEFAULT '',
                    actor TEXT NOT NULL DEFAULT '',
                    actor_is_bot INTEGER NOT NULL DEFAULT 0,
                    text_plain TEXT NOT NULL DEFAULT '',
                    received_at REAL NOT NULL,
                    available_at REAL NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    lease_until REAL,
                    sent_at REAL,
                    last_error TEXT
                );
                CREATE TABLE IF NOT EXISTS repositories (
                    full_name TEXT PRIMARY KEY,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_webhook_events_ready
                    ON webhook_events(status, available_at, lease_until, received_at);
                CREATE INDEX IF NOT EXISTS idx_webhook_events_type
                    ON webhook_events(event_type, received_at);
                CREATE INDEX IF NOT EXISTS idx_webhook_events_received
                    ON webhook_events(received_at);
                """
            )
            await connection.execute("BEGIN IMMEDIATE")
            await self._migrate(connection)
            await connection.commit()

    @staticmethod
    async def _migrate(connection: aiosqlite.Connection) -> None:
        """Add columns introduced after the initial schema (idempotent)."""
        async with connection.execute("PRAGMA table_info(webhook_events)") as cursor:
            existing = {row["name"] for row in await cursor.fetchall()}
        if "severity" not in existing:
            await connection.execute(
                "ALTER TABLE webhook_events ADD COLUMN severity TEXT NOT NULL DEFAULT 'info'"
            )
        if "buttons" not in existing:
            await connection.execute(
                "ALTER TABLE webhook_events ADD COLUMN buttons TEXT NOT NULL DEFAULT '[]'"
            )
        for column in ("repository", "title", "action", "text_plain", "actor", "pr_author"):
            if column not in existing:
                await connection.execute(
                    f"ALTER TABLE webhook_events ADD COLUMN {column} TEXT NOT NULL DEFAULT ''"
                )
        if "actor_is_bot" not in existing:
            await connection.execute(
                "ALTER TABLE webhook_events ADD COLUMN actor_is_bot INTEGER NOT NULL DEFAULT 0"
            )

    async def check_ready(self) -> None:
        async with self._connection() as connection:
            async with connection.execute("SELECT COUNT(*) FROM webhook_events") as cursor:
                await cursor.fetchone()

    async def enqueue(
        self,
        delivery_id: str,
        body_digest: str,
        event_type: str,
        message_html: str | None,
        severity: str = "info",
        buttons: list[dict[str, str]] | None = None,
        repository: str = "",
        title: str = "",
        action: str = "",
        text_plain: str = "",
        actor: str = "",
        actor_is_bot: bool = False,
        pr_author: str = "",
    ) -> EnqueueResult:
        now = time.time()
        status: QueueStatus = "pending" if message_html is not None else "ignored"
        buttons_json = json.dumps(buttons or [], separators=(",", ":"))
        async with self._connection() as connection:
            cursor = await connection.execute(
                """
                INSERT OR IGNORE INTO webhook_events (
                    delivery_id, body_digest, event_type, status, message_html,
                    severity, buttons, repository, title, action, actor, actor_is_bot, text_plain,
                    received_at, available_at, pr_author
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    delivery_id,
                    body_digest,
                    event_type,
                    status,
                    message_html,
                    severity,
                    buttons_json,
                    repository,
                    title,
                    action,
                    actor,
                    1 if actor_is_bot else 0,
                    text_plain,
                    now,
                    now,
                    pr_author,
                ),
            )
            await connection.commit()
            return EnqueueResult(inserted=cursor.rowcount == 1, status=status)

    async def claim_next(self, lease_seconds: int) -> QueueItem | None:
        now = time.time()
        async with self._connection() as connection:
            await connection.execute("BEGIN IMMEDIATE")
            async with connection.execute(
                """
                SELECT delivery_id, event_type, message_html, attempts, severity, buttons
                FROM webhook_events
                WHERE (status = 'pending' AND available_at <= ?)
                   OR (status = 'processing' AND lease_until <= ?)
                ORDER BY received_at, delivery_id
                LIMIT 1
                """,
                (now, now),
            ) as cursor:
                row = await cursor.fetchone()

            if row is None:
                await connection.commit()
                return None

            await connection.execute(
                """
                UPDATE webhook_events
                SET status = 'processing', attempts = attempts + 1, lease_until = ?
                WHERE delivery_id = ?
                """,
                (now + lease_seconds, row["delivery_id"]),
            )
            await connection.commit()
            if row["message_html"] is None:
                raise RuntimeError("Queued event has no message")
            return QueueItem(
                delivery_id=row["delivery_id"],
                event_type=row["event_type"],
                message_html=row["message_html"],
                attempts=row["attempts"] + 1,
                severity=row["severity"] or "info",
                buttons=self._parse_buttons(row["buttons"]),
            )

    @staticmethod
    def _parse_buttons(raw: str | None) -> list[dict[str, str]]:
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if not isinstance(parsed, list):
            return []
        return [
            {"text": str(item["text"]), "url": str(item["url"])}
            for item in parsed
            if isinstance(item, dict) and "text" in item and "url" in item
        ]

    async def mark_sent(self, delivery_id: str) -> None:
        async with self._connection() as connection:
            cursor = await connection.execute(
                """
                UPDATE webhook_events
                SET status = 'sent', sent_at = ?, lease_until = NULL, last_error = NULL
                WHERE delivery_id = ? AND status = 'processing'
                """,
                (time.time(), delivery_id),
            )
            await connection.commit()
            if cursor.rowcount != 1:
                raise RuntimeError("Could not mark claimed event as sent")

    async def record_failure(
        self,
        item: QueueItem,
        error_code: str,
        retry_delay: float,
        max_attempts: int,
        retryable: bool,
    ) -> QueueStatus:
        status: QueueStatus = "pending" if retryable and item.attempts < max_attempts else "failed"
        available_at = time.time() + retry_delay if status == "pending" else time.time()
        async with self._connection() as connection:
            cursor = await connection.execute(
                """
                UPDATE webhook_events
                SET status = ?, available_at = ?, lease_until = NULL, last_error = ?
                WHERE delivery_id = ? AND status = 'processing'
                """,
                (status, available_at, error_code[:200], item.delivery_id),
            )
            await connection.commit()
            if cursor.rowcount != 1:
                raise RuntimeError("Could not record failure for claimed event")
        return status

    async def purge_old_completed(self, now: float | None = None) -> int:
        cutoff = (time.time() if now is None else now) - self.retention_days * 86400
        async with self._connection() as connection:
            cursor = await connection.execute(
                """
                DELETE FROM webhook_events
                WHERE status IN ('sent', 'ignored') AND received_at < ?
                """,
                (cutoff,),
            )
            await connection.commit()
            return cursor.rowcount

    async def counts(self) -> dict[str, int]:
        async with self._connection() as connection:
            async with connection.execute(
                "SELECT status, COUNT(*) AS count FROM webhook_events GROUP BY status"
            ) as cursor:
                rows = await cursor.fetchall()
        return {row["status"]: row["count"] for row in rows}

    async def oldest_pending_age_seconds(self, now: float | None = None) -> float:
        """Age of the oldest still-actionable (pending/processing) event."""
        current = time.time() if now is None else now
        async with self._connection() as connection:
            async with connection.execute(
                """
                SELECT MIN(received_at) AS oldest
                FROM webhook_events
                WHERE status IN ('pending', 'processing')
                """
            ) as cursor:
                row = await cursor.fetchone()
        if row is None or row["oldest"] is None:
            return 0.0
        return max(0.0, current - row["oldest"])

    # ------------------------------------------------------------------
    # Dashboard read queries
    # ------------------------------------------------------------------
    _LIST_COLUMNS = (
        "delivery_id, event_type, status, severity, repository, title, action, "
        "actor, actor_is_bot, pr_author, message_html, received_at, sent_at, attempts, last_error"
    )

    async def list_events(
        self,
        limit: int = 25,
        offset: int = 0,
        status: str | None = None,
        event_type: str | None = None,
        severity: str | None = None,
        search: str | None = None,
        notifications_only: bool = False,
        repository: str | None = None,
        actor: str | None = None,
        actor_is_bot: bool | None = None,
        action: str | None = None,
        pr_author: str | None = None,
    ) -> tuple[list[dict[str, object]], int]:
        where: list[str] = []
        params: list[object] = []
        if notifications_only:
            where.append("message_html IS NOT NULL AND status != 'ignored'")
        if repository:
            where.append("repository = ? COLLATE NOCASE")
            params.append(repository)
        if status:
            where.append("status = ?")
            params.append(status)
        if event_type:
            where.append("event_type = ?")
            params.append(event_type)
        if severity:
            where.append("severity = ?")
            params.append(severity)
        if action:
            where.append("action = ?")
            params.append(action)
        if pr_author:
            where.append("pr_author = ? COLLATE NOCASE")
            params.append(pr_author)
        if actor:
            where.append("actor = ? COLLATE NOCASE")
            params.append(actor)
        if actor_is_bot is not None:
            where.append("actor != '' AND actor_is_bot = ?")
            params.append(1 if actor_is_bot else 0)
        if search:
            where.append("(title LIKE ? OR repository LIKE ? OR text_plain LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like, like])
        clause = f"WHERE {' AND '.join(where)}" if where else ""

        async with self._connection() as connection:
            async with connection.execute(
                f"SELECT COUNT(*) AS total FROM webhook_events {clause}",
                params,
            ) as cursor:
                total_row = await cursor.fetchone()
            total = int(total_row["total"]) if total_row is not None else 0

            async with connection.execute(
                f"""
                SELECT {self._LIST_COLUMNS}
                FROM webhook_events
                {clause}
                ORDER BY received_at DESC, delivery_id
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ) as cursor:
                rows = await cursor.fetchall()
        return [dict(row) for row in rows], total

    async def get_event(self, delivery_id: str) -> dict[str, object] | None:
        async with self._connection() as connection:
            async with connection.execute(
                """
                SELECT delivery_id, event_type, status, severity, repository, title,
                       action, message_html, buttons, received_at, sent_at, attempts,
                       actor, actor_is_bot, pr_author, last_error, available_at, lease_until
                FROM webhook_events
                WHERE delivery_id = ?
                """,
                (delivery_id,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return None
        record = dict(row)
        record["buttons"] = self._parse_buttons(record.get("buttons"))  # type: ignore[arg-type]
        return record

    async def event_type_counts(self, since: float | None = None) -> dict[str, int]:
        clause = "WHERE received_at >= ?" if since is not None else ""
        params = (since,) if since is not None else ()
        async with self._connection() as connection:
            async with connection.execute(
                f"SELECT event_type, COUNT(*) AS count FROM webhook_events {clause} "
                "GROUP BY event_type ORDER BY count DESC",
                params,
            ) as cursor:
                rows = await cursor.fetchall()
        return {row["event_type"]: int(row["count"]) for row in rows}

    async def severity_counts(self, since: float | None = None) -> dict[str, int]:
        clause = "WHERE received_at >= ?" if since is not None else ""
        params = (since,) if since is not None else ()
        async with self._connection() as connection:
            async with connection.execute(
                f"SELECT severity, COUNT(*) AS count FROM webhook_events {clause} "
                "GROUP BY severity",
                params,
            ) as cursor:
                rows = await cursor.fetchall()
        return {row["severity"]: int(row["count"]) for row in rows}

    async def daily_counts(
        self,
        days: int = 14,
        now: float | None = None,
    ) -> list[dict[str, object]]:
        """Event counts per UTC day for the last ``days`` days (oldest first)."""
        current = datetime.datetime.fromtimestamp(time.time() if now is None else now, datetime.UTC)
        start_day = (current - datetime.timedelta(days=days - 1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        since = start_day.timestamp()
        async with self._connection() as connection:
            async with connection.execute(
                "SELECT received_at FROM webhook_events WHERE received_at >= ?",
                (since,),
            ) as cursor:
                rows = await cursor.fetchall()

        buckets: dict[str, int] = {}
        for offset in range(days):
            day = (start_day + datetime.timedelta(days=offset)).strftime("%Y-%m-%d")
            buckets[day] = 0
        for row in rows:
            day = datetime.datetime.fromtimestamp(row["received_at"], datetime.UTC).strftime(
                "%Y-%m-%d"
            )
            if day in buckets:
                buckets[day] += 1
        return [{"day": day, "count": count} for day, count in buckets.items()]

    async def repository_counts(self, since: float | None = None) -> dict[str, int]:
        clause = "WHERE repository != ''"
        params: list[object] = []
        if since is not None:
            clause += " AND received_at >= ?"
            params.append(since)
        async with self._connection() as connection:
            async with connection.execute(
                f"SELECT repository, COUNT(*) AS count FROM webhook_events {clause} "
                "GROUP BY repository ORDER BY count DESC",
                params,
            ) as cursor:
                rows = await cursor.fetchall()
        return {row["repository"]: int(row["count"]) for row in rows}

    async def get_repository(self, full_name: str) -> dict[str, object] | None:
        async with self._connection() as connection:
            async with connection.execute(
                "SELECT full_name, enabled, created_at FROM repositories WHERE full_name = ?",
                (full_name.casefold(),),
            ) as cursor:
                row = await cursor.fetchone()
        return dict(row) if row else None

    async def upsert_repository(self, full_name: str, enabled: bool = True) -> None:
        async with self._connection() as connection:
            await connection.execute(
                """
                INSERT INTO repositories (full_name, enabled, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(full_name) DO UPDATE SET enabled = excluded.enabled
                """,
                (full_name.casefold(), 1 if enabled else 0, time.time()),
            )
            await connection.commit()

    async def list_repositories(self) -> list[dict[str, object]]:
        async with self._connection() as connection:
            async with connection.execute(
                "SELECT full_name, enabled, created_at FROM repositories ORDER BY full_name"
            ) as cursor:
                rows = await cursor.fetchall()
        return [dict(r) for r in rows]
