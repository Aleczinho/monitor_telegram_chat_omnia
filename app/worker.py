import asyncio
import logging
import random
import time

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse, PlainTextResponse

from app.config import Settings
from app.handlers.commands import handle_command
from app.logging_config import configure_logging
from app.metrics import metrics
from app.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from app.observability import render_metrics
from app.queue_store import QueueItem, QueueStore
from app.telegram import TelegramClient, TelegramError

logger = logging.getLogger(__name__)


class TelegramWorker:
    def __init__(
        self,
        settings: Settings,
        queue: QueueStore,
        telegram: TelegramClient,
    ) -> None:
        self.settings = settings
        self.queue = queue
        self.telegram = telegram

    async def run_once(self) -> bool:
        item = await self.queue.claim_next(self.settings.worker_lease_seconds)
        if item is None:
            return False

        try:
            await self.telegram.send_message(item.message_html, item.buttons)
        except TelegramError as error:
            retry_delay = self._retry_delay(item, error)
            status = await self.queue.record_failure(
                item,
                error.code,
                retry_delay,
                self.settings.worker_max_attempts,
                error.retryable,
            )
            metrics.inc("telegram_delivery_failed_total", status=status, error=error.code)
            logger.log(
                logging.WARNING if status == "pending" else logging.ERROR,
                "telegram_delivery_failed",
                extra={
                    "delivery_id": item.delivery_id,
                    "event_type": item.event_type,
                    "status": status,
                    "attempts": item.attempts,
                    "error_type": error.code,
                },
            )
        else:
            await self.queue.mark_sent(item.delivery_id)
            metrics.inc("telegram_delivery_sent_total", severity=item.severity)
            logger.info(
                "telegram_delivery_sent",
                extra={
                    "delivery_id": item.delivery_id,
                    "event_type": item.event_type,
                    "status": "sent",
                    "attempts": item.attempts,
                },
            )
        return True

    async def run_forever(self, stop_event: asyncio.Event | None = None) -> None:
        stop = stop_event or asyncio.Event()
        next_cleanup = time.monotonic() + 86400
        update_offset: int | None = None
        while not stop.is_set():
            processed = await self.run_once()

            # Poll Telegram commands (only when idle to avoid blocking the queue)
            if not processed:
                try:
                    updates = await self.telegram.get_updates(offset=update_offset)
                    for update in updates:
                        update_id = update.get("update_id")
                        if isinstance(update_id, int):
                            update_offset = update_id + 1
                        message = update.get("message")
                        if not isinstance(message, dict):
                            continue
                        text = message.get("text")
                        chat = message.get("chat")
                        if not isinstance(text, str) or not isinstance(chat, dict):
                            continue
                        chat_id = chat.get("id")
                        if chat_id != self._chat_id_int:
                            continue
                        reply = await handle_command(text, self.queue)
                        if reply:
                            await self.telegram.send_message(reply)
                except Exception as exc:  # noqa: BLE001 — commands never break delivery
                    logger.warning(
                        "telegram_command_error", extra={"error_type": type(exc).__name__}
                    )
                try:
                    await asyncio.wait_for(
                        stop.wait(),
                        timeout=self.settings.worker_poll_interval_seconds,
                    )
                except TimeoutError:
                    pass
            if time.monotonic() >= next_cleanup:
                await self.queue.purge_old_completed()
                next_cleanup = time.monotonic() + 86400

    @property
    def _chat_id_int(self) -> int | None:
        try:
            return int(self.settings.telegram_chat_id or "")
        except ValueError:
            return None

    def _retry_delay(self, item: QueueItem, error: TelegramError) -> float:
        if error.retry_after is not None:
            return error.retry_after
        ceiling = min(
            self.settings.worker_retry_base_seconds * (2 ** (item.attempts - 1)),
            3600,
        )
        return random.uniform(0.8 * ceiling, 1.2 * ceiling)


def create_worker_app(queue: QueueStore) -> FastAPI:
    """Minimal HTTP surface for worker observability (health + metrics)."""
    application = FastAPI(title="GitHub Telegram Monitor (worker)")
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(RequestContextMiddleware)

    @application.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/health/ready")
    async def readiness() -> JSONResponse:
        try:
            await queue.check_ready()
        except Exception as exc:  # noqa: BLE001 - report readiness, never crash
            logger.error("worker_readiness_failed", extra={"error_type": type(exc).__name__})
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "dependencies": {"sqlite": "unavailable"}},
            )
        return JSONResponse(
            status_code=200,
            content={"status": "ready", "dependencies": {"sqlite": "ok"}},
        )

    @application.get("/metrics", response_class=PlainTextResponse)
    async def prometheus_metrics() -> PlainTextResponse:
        try:
            body = await render_metrics(queue)
        except Exception as exc:  # noqa: BLE001 - never leak internals; signal 503
            logger.error("worker_metrics_render_failed", extra={"error_type": type(exc).__name__})
            return PlainTextResponse("", status_code=503)
        return PlainTextResponse(
            body,
            headers={"Content-Type": "text/plain; version=0.0.4; charset=utf-8"},
        )

    return application


async def run_worker() -> None:
    settings = Settings()
    settings.require_telegram_credentials()
    configure_logging(settings.log_level)
    queue = QueueStore(settings.database_path, settings.dedup_retention_days)
    await queue.initialize()

    http_server: asyncio.Task[None] | None = None
    if settings.worker_http_port is not None:
        server = uvicorn.Server(
            uvicorn.Config(
                create_worker_app(queue),
                host=settings.worker_http_host,
                port=settings.worker_http_port,
                log_config=None,
            )
        )
        http_server = asyncio.create_task(server.serve())

    try:
        async with TelegramClient(settings) as telegram:
            worker = TelegramWorker(settings, queue, telegram)
            await worker.run_forever()
    finally:
        if http_server is not None:
            http_server.cancel()
            try:
                await http_server
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass


if __name__ == "__main__":
    asyncio.run(run_worker())
