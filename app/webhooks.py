"""Отправка событий во внешнюю систему: outbox + фоновый воркер с повторами и HMAC-подписью."""
import asyncio
import hashlib
import hmac
import json
import logging
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

import httpx

from .config import Settings
from .db import connect, now_iso

logger = logging.getLogger(__name__)


def enqueue_event(conn: sqlite3.Connection, event_type: str, data: dict) -> str:
    """Кладёт событие в outbox. Вызывается внутри транзакции, которая меняет запись:
    либо сохраняются и запись, и событие, либо ничего."""
    event_id = str(uuid.uuid4())
    created_at = now_iso()
    payload = {"event_id": event_id, "event": event_type, "occurred_at": created_at, "data": data}
    conn.execute(
        """
        INSERT INTO webhook_outbox (event_id, event_type, payload, next_attempt_at, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (event_id, event_type, json.dumps(payload, ensure_ascii=False), created_at, created_at),
    )
    return event_id


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def retry_delay_seconds(attempts: int) -> int:
    """Экспоненциальная пауза: 5, 10, 20, 40 … секунд, не больше 10 минут."""
    return min(5 * 2 ** (attempts - 1), 600)


async def deliver_due(conn: sqlite3.Connection, settings: Settings, client: httpx.AsyncClient) -> int:
    """Отправляет события, у которых подошло время попытки. Возвращает число попыток."""
    if not settings.webhook_url:
        return 0
    rows = conn.execute(
        """
        SELECT id, event_id, event_type, payload, attempts FROM webhook_outbox
        WHERE status = 'pending' AND next_attempt_at <= ?
        ORDER BY id LIMIT 20
        """,
        (now_iso(),),
    ).fetchall()

    for row in rows:
        body = row["payload"].encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-Webhook-Event": row["event_type"],
            "X-Webhook-Id": row["event_id"],
            "X-Webhook-Signature": sign(settings.webhook_secret, body),
        }
        error = None
        try:
            response = await client.post(settings.webhook_url, content=body, headers=headers)
            if not response.is_success:
                error = f"HTTP {response.status_code}"
        except httpx.HTTPError as exc:
            error = f"{type(exc).__name__}: {exc}"

        attempts = row["attempts"] + 1
        if error is None:
            conn.execute(
                "UPDATE webhook_outbox SET status = 'delivered', attempts = ?, last_error = NULL,"
                " delivered_at = ? WHERE id = ?",
                (attempts, now_iso(), row["id"]),
            )
            logger.info("Webhook %s (%s) доставлен", row["event_id"], row["event_type"])
        elif attempts >= settings.webhook_max_attempts:
            conn.execute(
                "UPDATE webhook_outbox SET status = 'failed', attempts = ?, last_error = ? WHERE id = ?",
                (attempts, error, row["id"]),
            )
            logger.error("Webhook %s не доставлен за %s попыток: %s", row["event_id"], attempts, error)
        else:
            next_attempt = datetime.now(timezone.utc) + timedelta(seconds=retry_delay_seconds(attempts))
            conn.execute(
                "UPDATE webhook_outbox SET attempts = ?, last_error = ?, next_attempt_at = ? WHERE id = ?",
                (attempts, error, next_attempt.isoformat(timespec="seconds"), row["id"]),
            )
            logger.warning("Webhook %s: попытка %s не удалась (%s)", row["event_id"], attempts, error)
    return len(rows)


async def run_worker(settings: Settings, stop: asyncio.Event) -> None:
    """Цикл опроса outbox; живёт вместе с приложением (см. lifespan в main.py)."""
    conn = connect(settings.db_path)
    try:
        async with httpx.AsyncClient(timeout=settings.webhook_timeout_seconds) as client:
            while not stop.is_set():
                try:
                    await deliver_due(conn, settings, client)
                except Exception:
                    logger.exception("Ошибка воркера webhook")
                try:
                    await asyncio.wait_for(stop.wait(), timeout=settings.webhook_poll_seconds)
                except asyncio.TimeoutError:
                    pass
    finally:
        conn.close()
