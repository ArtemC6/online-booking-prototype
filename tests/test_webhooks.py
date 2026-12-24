import asyncio
import json

import httpx

from app.db import connect
from app.webhooks import deliver_due, sign
from tests.helpers import book, login, new_admin, tomorrow


def _create_booking(new_client):
    _, calendar = new_admin(new_client)
    client = new_client()
    login(client, "+79990000002")
    assert book(client, calendar["slug"], tomorrow()).status_code == 201


def _deliver(settings, handler):
    """Один проход воркера с подменённым HTTP-транспортом; возвращает строки outbox."""
    conn = connect(settings.db_path)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            await deliver_due(conn, settings, http)

    try:
        asyncio.run(run())
        return [dict(row) for row in conn.execute("SELECT * FROM webhook_outbox ORDER BY id")]
    finally:
        conn.close()


def test_webhook_is_signed_and_marked_delivered(new_client, settings):
    _create_booking(new_client)
    received = []

    def handler(request):
        received.append(request)
        return httpx.Response(200)

    rows = _deliver(settings, handler)

    assert len(received) == 1
    request = received[0]
    payload = json.loads(request.content)
    assert payload["event"] == "booking.created"
    assert request.headers["X-Webhook-Id"] == payload["event_id"]
    assert request.headers["X-Webhook-Signature"] == sign(settings.webhook_secret, request.content)
    assert rows[0]["status"] == "delivered"
    assert rows[0]["attempts"] == 1


def test_failed_delivery_is_postponed(new_client, settings):
    _create_booking(new_client)

    rows = _deliver(settings, lambda request: httpx.Response(503))
    assert rows[0]["status"] == "pending"
    assert rows[0]["attempts"] == 1
    assert rows[0]["last_error"] == "HTTP 503"

    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200)

    # Следующая попытка запланирована с паузой, поэтому сразу повторно не отправляем.
    _deliver(settings, handler)
    assert calls == []


def test_mock_receiver_checks_signature_and_ignores_duplicates(new_client, settings):
    client = new_client()
    body = json.dumps({"event_id": "e-1", "event": "booking.created", "data": {}}).encode()

    bad = client.post("/mock/webhook", content=body, headers={"X-Webhook-Signature": "sha256=bad"})
    assert bad.status_code == 401

    headers = {"X-Webhook-Signature": sign(settings.webhook_secret, body), "Content-Type": "application/json"}
    assert client.post("/mock/webhook", content=body, headers=headers).json() == {"ok": True, "duplicate": False}
    assert client.post("/mock/webhook", content=body, headers=headers).json()["duplicate"] is True
    assert [event["event_id"] for event in client.get("/api/mock/events").json()] == ["e-1"]


def test_mock_receiver_can_simulate_outage(new_client, settings):
    client = new_client()
    assert client.put("/api/mock/failure", json={"enabled": True}).status_code == 200
    body = b'{"event_id": "e-2", "event": "booking.created"}'
    headers = {"X-Webhook-Signature": sign(settings.webhook_secret, body)}
    assert client.post("/mock/webhook", content=body, headers=headers).status_code == 503
