"""Имитация внешней системы (например, CRM), которая принимает webhook.

Живёт в том же процессе только ради удобства демонстрации: воркер ходит к ней
по HTTP так же, как ходил бы к любому внешнему URL (см. WEBHOOK_URL).
"""
import hmac
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from ..db import connect, now_iso
from ..deps import Db
from ..webhooks import sign

router = APIRouter(tags=["mock"])


class FailureIn(BaseModel):
    enabled: bool


def _store_event(db_path: str, event_id: str, event_type: str, payload: str) -> bool:
    conn = connect(db_path)
    try:
        cursor = conn.execute(
            "INSERT OR IGNORE INTO mock_received_webhooks (event_id, event_type, payload, received_at)"
            " VALUES (?, ?, ?, ?)",
            (event_id, event_type, payload, now_iso()),
        )
        return cursor.rowcount == 1
    finally:
        conn.close()


@router.post("/mock/webhook")
async def receive_webhook(request: Request):
    if request.app.state.mock_failure:
        raise HTTPException(status_code=503, detail="Имитация недоступности внешней системы")

    settings = request.app.state.settings
    body = await request.body()
    signature = request.headers.get("X-Webhook-Signature", "")
    if not hmac.compare_digest(sign(settings.webhook_secret, body).encode(), signature.encode()):
        raise HTTPException(status_code=401, detail="Неверная подпись")
    try:
        payload = json.loads(body)
        event_id = str(payload["event_id"])
        event_type = str(payload["event"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="Некорректное тело запроса") from None

    # Повторная доставка того же event_id не создаёт дубль — получатель идемпотентен.
    created = await run_in_threadpool(_store_event, settings.db_path, event_id, event_type, body.decode("utf-8"))
    return {"ok": True, "duplicate": not created}


@router.get("/api/mock/events")
def received_events(conn: Db):
    rows = conn.execute(
        "SELECT event_id, event_type, payload, received_at FROM mock_received_webhooks ORDER BY id DESC LIMIT 50"
    ).fetchall()
    return [
        {
            "event_id": row["event_id"],
            "event": row["event_type"],
            "received_at": row["received_at"],
            "payload": json.loads(row["payload"]),
        }
        for row in rows
    ]


@router.get("/api/mock/outbox")
def outbox(conn: Db):
    rows = conn.execute(
        """
        SELECT event_id, event_type, status, attempts, next_attempt_at, last_error, created_at, delivered_at
        FROM webhook_outbox ORDER BY id DESC LIMIT 50
        """
    ).fetchall()
    return [dict(row) for row in rows]


@router.get("/api/mock/failure")
def get_failure(request: Request):
    return {"enabled": request.app.state.mock_failure}


@router.put("/api/mock/failure")
def set_failure(body: FailureIn, request: Request):
    request.app.state.mock_failure = body.enabled
    return {"enabled": body.enabled}
