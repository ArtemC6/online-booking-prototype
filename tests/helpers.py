from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = "Europe/Moscow"
ALL_WEEK = [{"weekday": weekday, "start": "10:00", "end": "13:00"} for weekday in range(7)]


def login(client, phone, first_name="Иван", last_name="Петров"):
    response = client.post(
        "/api/auth/verify",
        json={"phone": phone, "code": "0000", "first_name": first_name, "last_name": last_name},
    )
    assert response.status_code == 200, response.text
    return response.json()


def setup_calendar(client, booking_format="group", capacity=2, name="Студия"):
    response = client.put(
        "/api/admin/calendar",
        json={
            "business_name": name,
            "booking_format": booking_format,
            "capacity": capacity,
            "timezone": TZ,
            "working_days": ALL_WEEK,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def new_admin(new_client, phone="+79990000001", **calendar_options):
    admin = new_client()
    login(admin, phone, "Анна", "Иванова")
    return admin, setup_calendar(admin, **calendar_options)


def tomorrow():
    return (datetime.now(ZoneInfo(TZ)).date() + timedelta(days=1)).isoformat()


def book(client, slug, day, time="10:00"):
    return client.post(f"/api/calendars/{slug}/bookings", json={"date": day, "time": time})
