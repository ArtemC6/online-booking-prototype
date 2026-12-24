import json
from datetime import date, timedelta

from app.db import connect
from tests.helpers import ALL_WEEK, TZ, book, login, new_admin, tomorrow


def test_wrong_code_is_rejected(new_client):
    response = new_client().post(
        "/api/auth/verify",
        json={"phone": "+79990000001", "code": "1234", "first_name": "А", "last_name": "Б"},
    )
    assert response.status_code == 400


def test_new_phone_requires_names(new_client):
    response = new_client().post("/api/auth/verify", json={"phone": "+79990000001", "code": "0000"})
    assert response.status_code == 404


def test_same_phone_in_other_format_is_same_user(new_client):
    first = login(new_client(), "8 999 000-00-01")
    response = new_client().post("/api/auth/verify", json={"phone": "+7 (999) 000-00-01", "code": "0000"})
    assert response.status_code == 200
    assert response.json()["id"] == first["id"]


def test_private_endpoints_require_login(new_client):
    client = new_client()
    assert client.get("/api/my/bookings").status_code == 401
    assert client.get("/api/admin/calendar").status_code == 401


def test_admin_gets_link_and_public_schedule(new_client):
    _, calendar = new_admin(new_client, booking_format="group", capacity=5)
    assert calendar["public_path"] == f"/c/{calendar['slug']}"

    view = new_client().get(f"/api/calendars/{calendar['slug']}").json()
    assert view["title"] == "Студия"
    day = next(d for d in view["days"] if d["date"] == tomorrow())
    assert [slot["time"] for slot in day["slots"]] == ["10:00", "11:00", "12:00"]
    assert all(slot["free"] == 5 for slot in day["slots"])


def test_updating_schedule_keeps_the_link(new_client):
    admin, calendar = new_admin(new_client)
    response = admin.put(
        "/api/admin/calendar",
        json={"booking_format": "individual", "timezone": TZ, "working_days": ALL_WEEK[:2]},
    )
    assert response.status_code == 200
    assert response.json()["slug"] == calendar["slug"]
    assert response.json()["title"] == "Анна Иванова"  # без названия бизнеса — имя администратора
    assert len(response.json()["working_days"]) == 2


def test_schedule_validation(new_client):
    admin = new_client()
    login(admin, "+79990000001")
    reversed_hours = admin.put(
        "/api/admin/calendar",
        json={"booking_format": "individual", "timezone": TZ,
              "working_days": [{"weekday": 0, "start": "12:00", "end": "11:00"}]},
    )
    assert reversed_hours.status_code == 422
    tiny_group = admin.put(
        "/api/admin/calendar",
        json={"booking_format": "group", "capacity": 1, "timezone": TZ, "working_days": ALL_WEEK},
    )
    assert tiny_group.status_code == 422


def test_individual_format_allows_one_client(new_client):
    _, calendar = new_admin(new_client, booking_format="individual", capacity=10)
    assert calendar["capacity"] == 1
    first, second = new_client(), new_client()
    login(first, "+79990000002")
    login(second, "+79990000003")
    assert book(first, calendar["slug"], tomorrow()).status_code == 201
    assert book(second, calendar["slug"], tomorrow()).status_code == 409


def test_group_capacity_and_cancellation_frees_seat(new_client):
    _, calendar = new_admin(new_client, booking_format="group", capacity=2)
    slug, day = calendar["slug"], tomorrow()
    clients = []
    for index in range(3):
        client = new_client()
        login(client, f"+7999000001{index}")
        clients.append(client)

    first = book(clients[0], slug, day)
    assert first.status_code == 201
    assert book(clients[1], slug, day).status_code == 201
    assert book(clients[2], slug, day).status_code == 409

    cancelled = clients[0].post(f"/api/my/bookings/{first.json()['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert book(clients[2], slug, day).status_code == 201

    view = new_client().get(f"/api/calendars/{slug}").json()
    slot = next(s for d in view["days"] if d["date"] == day for s in d["slots"] if s["time"] == "10:00")
    assert slot["booked"] == 2
    assert slot["free"] == 0


def test_client_cannot_book_same_slot_twice(new_client):
    _, calendar = new_admin(new_client, booking_format="group", capacity=5)
    client = new_client()
    login(client, "+79990000002")
    assert book(client, calendar["slug"], tomorrow()).status_code == 201
    assert book(client, calendar["slug"], tomorrow()).status_code == 409


def test_booking_outside_schedule_is_rejected(new_client):
    _, calendar = new_admin(new_client)
    client = new_client()
    login(client, "+79990000002")
    assert book(client, calendar["slug"], tomorrow(), time="13:00").status_code == 422
    far_away = (date.fromisoformat(tomorrow()) + timedelta(days=60)).isoformat()
    assert book(client, calendar["slug"], far_away).status_code == 422
    assert book(client, calendar["slug"], "not-a-date").status_code == 422


def test_client_sees_bookings_of_different_admins(new_client):
    _, first_calendar = new_admin(new_client, phone="+79990000001")
    _, second_calendar = new_admin(new_client, phone="+79990000005", name="Йога")
    client = new_client()
    login(client, "+79990000002")
    assert book(client, first_calendar["slug"], tomorrow()).status_code == 201
    assert book(client, second_calendar["slug"], tomorrow(), time="11:00").status_code == 201

    bookings = client.get("/api/my/bookings").json()
    assert {b["calendar"]["slug"] for b in bookings} == {first_calendar["slug"], second_calendar["slug"]}
    assert all(b["can_cancel"] for b in bookings)


def test_cannot_cancel_someone_elses_booking(new_client):
    _, calendar = new_admin(new_client)
    owner, stranger = new_client(), new_client()
    login(owner, "+79990000002")
    login(stranger, "+79990000003")
    booking = book(owner, calendar["slug"], tomorrow()).json()
    assert stranger.post(f"/api/my/bookings/{booking['id']}/cancel").status_code == 404


def test_admin_sees_bookings(new_client):
    admin, calendar = new_admin(new_client)
    client = new_client()
    login(client, "+79990000002", "Ольга", "Смирнова")
    book(client, calendar["slug"], tomorrow())
    bookings = admin.get("/api/admin/bookings").json()
    assert [(b["client"]["first_name"], b["time"]) for b in bookings] == [("Ольга", "10:00")]


def test_booking_and_cancellation_are_put_into_outbox(new_client, settings):
    _, calendar = new_admin(new_client)
    client = new_client()
    login(client, "+79990000002")
    booking = book(client, calendar["slug"], tomorrow()).json()
    client.post(f"/api/my/bookings/{booking['id']}/cancel")

    conn = connect(settings.db_path)
    try:
        rows = conn.execute("SELECT event_type, payload FROM webhook_outbox ORDER BY id").fetchall()
    finally:
        conn.close()
    assert [row["event_type"] for row in rows] == ["booking.created", "booking.cancelled"]
    created = json.loads(rows[0]["payload"])
    assert created["data"]["id"] == booking["id"]
    assert created["data"]["client"]["phone"] == "+79990000002"
