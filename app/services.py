"""Бизнес-логика: календарь администратора, расписание, запись и отмена.

Роуты только валидируют вход и вызывают эти функции, поэтому их можно тестировать
напрямую, без HTTP (так сделан тест на параллельную запись).
"""
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from .db import now_iso, transaction
from .schedule import SLOT_MINUTES, day_slots, slot_start, upcoming_days
from .webhooks import enqueue_event


class BookingError(Exception):
    """Ожидаемая ошибка бизнес-правила; превращается в HTTP-ответ с этим кодом."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


CALENDAR_SELECT = """
SELECT c.*, u.first_name AS owner_first_name, u.last_name AS owner_last_name
FROM calendars c JOIN users u ON u.id = c.owner_id
"""

BOOKING_SELECT = """
SELECT b.id, b.status, b.slot_date, b.slot_time, b.created_at, b.cancelled_at,
       c.slug, c.business_name, c.booking_format, c.capacity, c.timezone,
       o.first_name AS owner_first_name, o.last_name AS owner_last_name,
       cl.first_name AS client_first_name, cl.last_name AS client_last_name, cl.phone AS client_phone,
       (SELECT COUNT(*) FROM bookings x
        WHERE x.calendar_id = b.calendar_id AND x.slot_date = b.slot_date
          AND x.slot_time = b.slot_time AND x.status = 'active') AS booked
FROM bookings b
JOIN calendars c ON c.id = b.calendar_id
JOIN users o ON o.id = c.owner_id
JOIN users cl ON cl.id = b.client_id
"""


# --- Календарь администратора -------------------------------------------------

def get_calendar_by_slug(conn: sqlite3.Connection, slug: str) -> Optional[sqlite3.Row]:
    return conn.execute(CALENDAR_SELECT + " WHERE c.slug = ?", (slug,)).fetchone()


def get_calendar_by_owner(conn: sqlite3.Connection, owner_id: int) -> Optional[sqlite3.Row]:
    return conn.execute(CALENDAR_SELECT + " WHERE c.owner_id = ?", (owner_id,)).fetchone()


def calendar_title(calendar: sqlite3.Row) -> str:
    return calendar["business_name"] or f"{calendar['owner_first_name']} {calendar['owner_last_name']}"


def load_working_hours(conn: sqlite3.Connection, calendar_id: int) -> dict[int, tuple[str, str]]:
    rows = conn.execute(
        "SELECT weekday, start_time, end_time FROM working_hours WHERE calendar_id = ? ORDER BY weekday",
        (calendar_id,),
    )
    return {row["weekday"]: (row["start_time"], row["end_time"]) for row in rows}


def save_calendar(
    conn: sqlite3.Connection,
    owner_id: int,
    *,
    business_name: Optional[str],
    booking_format: str,
    capacity: int,
    timezone_name: str,
    working_days: list[tuple[int, str, str]],
) -> None:
    """Создаёт календарь (с новой уникальной ссылкой) или обновляет настройки существующего.

    Уже сделанные записи не трогаем: если администратор сузил расписание или уменьшил
    число мест, существующие клиенты остаются записанными, ограничение действует на новые записи.
    """
    now = now_iso()
    with transaction(conn):
        existing = conn.execute("SELECT id FROM calendars WHERE owner_id = ?", (owner_id,)).fetchone()
        if existing is None:
            cursor = conn.execute(
                """
                INSERT INTO calendars
                    (owner_id, slug, business_name, booking_format, capacity, timezone, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (owner_id, secrets.token_urlsafe(6), business_name, booking_format, capacity,
                 timezone_name, now, now),
            )
            calendar_id = cursor.lastrowid
        else:
            calendar_id = existing["id"]
            conn.execute(
                """
                UPDATE calendars
                SET business_name = ?, booking_format = ?, capacity = ?, timezone = ?, updated_at = ?
                WHERE id = ?
                """,
                (business_name, booking_format, capacity, timezone_name, now, calendar_id),
            )
            conn.execute("DELETE FROM working_hours WHERE calendar_id = ?", (calendar_id,))
        conn.executemany(
            "INSERT INTO working_hours (calendar_id, weekday, start_time, end_time) VALUES (?, ?, ?, ?)",
            [(calendar_id, weekday, start, end) for weekday, start, end in working_days],
        )


def calendar_settings(conn: sqlite3.Connection, calendar: sqlite3.Row) -> dict:
    hours = load_working_hours(conn, calendar["id"])
    return {
        "slug": calendar["slug"],
        "public_path": f"/c/{calendar['slug']}",
        "title": calendar_title(calendar),
        "business_name": calendar["business_name"],
        "booking_format": calendar["booking_format"],
        "capacity": calendar["capacity"],
        "timezone": calendar["timezone"],
        "working_days": [
            {"weekday": weekday, "start": start, "end": end} for weekday, (start, end) in hours.items()
        ],
    }


def calendar_now(calendar: sqlite3.Row) -> datetime:
    return datetime.now(ZoneInfo(calendar["timezone"]))


# --- Публичное расписание -----------------------------------------------------

def build_calendar_view(
    conn: sqlite3.Connection,
    calendar: sqlite3.Row,
    horizon_days: int,
    viewer_id: Optional[int],
    now: Optional[datetime] = None,
) -> dict:
    """Свободные слоты на horizon_days дней вперёд; прошедшие слоты не показываем."""
    tz = ZoneInfo(calendar["timezone"])
    now = now or datetime.now(tz)
    hours = load_working_hours(conn, calendar["id"])
    days = upcoming_days(now.date(), horizon_days)
    period = (calendar["id"], days[0].isoformat(), days[-1].isoformat())

    booked = {
        (row["slot_date"], row["slot_time"]): row["taken"]
        for row in conn.execute(
            """
            SELECT slot_date, slot_time, COUNT(*) AS taken FROM bookings
            WHERE calendar_id = ? AND status = 'active' AND slot_date BETWEEN ? AND ?
            GROUP BY slot_date, slot_time
            """,
            period,
        )
    }
    mine: set[tuple[str, str]] = set()
    if viewer_id is not None:
        mine = {
            (row["slot_date"], row["slot_time"])
            for row in conn.execute(
                """
                SELECT slot_date, slot_time FROM bookings
                WHERE calendar_id = ? AND status = 'active' AND slot_date BETWEEN ? AND ? AND client_id = ?
                """,
                (*period, viewer_id),
            )
        }

    result_days = []
    for day in days:
        window = hours.get(day.weekday())
        if window is None:
            continue
        slots = []
        for slot_time in day_slots(*window):
            if slot_start(day, slot_time, tz) <= now:
                continue
            key = (day.isoformat(), slot_time)
            taken = booked.get(key, 0)
            slots.append({
                "time": slot_time,
                "booked": taken,
                "free": max(calendar["capacity"] - taken, 0),
                "mine": key in mine,
            })
        if slots:
            result_days.append({"date": day.isoformat(), "weekday": day.weekday(), "slots": slots})

    return {
        "slug": calendar["slug"],
        "title": calendar_title(calendar),
        "admin_name": f"{calendar['owner_first_name']} {calendar['owner_last_name']}",
        "booking_format": calendar["booking_format"],
        "capacity": calendar["capacity"],
        "timezone": calendar["timezone"],
        "duration_minutes": SLOT_MINUTES,
        "days": result_days,
    }


# --- Записи -------------------------------------------------------------------

def _starts_at(row: sqlite3.Row) -> datetime:
    return slot_start(date.fromisoformat(row["slot_date"]), row["slot_time"], ZoneInfo(row["timezone"]))


def booking_to_dict(row: sqlite3.Row) -> dict:
    starts = _starts_at(row)
    admin_name = f"{row['owner_first_name']} {row['owner_last_name']}"
    return {
        "id": row["id"],
        "status": row["status"],
        "date": row["slot_date"],
        "time": row["slot_time"],
        "timezone": row["timezone"],
        "duration_minutes": SLOT_MINUTES,
        "starts_at": starts.isoformat(),
        "ends_at": (starts + timedelta(minutes=SLOT_MINUTES)).isoformat(),
        "created_at": row["created_at"],
        "cancelled_at": row["cancelled_at"],
        "calendar": {
            "slug": row["slug"],
            "title": row["business_name"] or admin_name,
            "business_name": row["business_name"],
            "admin_name": admin_name,
            "booking_format": row["booking_format"],
            "capacity": row["capacity"],
            "booked": row["booked"],
        },
        "client": {
            "first_name": row["client_first_name"],
            "last_name": row["client_last_name"],
            "phone": row["client_phone"],
        },
    }


def booking_snapshot(conn: sqlite3.Connection, booking_id: int) -> dict:
    row = conn.execute(BOOKING_SELECT + " WHERE b.id = ?", (booking_id,)).fetchone()
    return booking_to_dict(row)


def create_booking(
    conn: sqlite3.Connection,
    calendar: sqlite3.Row,
    client_id: int,
    slot_date: str,
    slot_time: str,
    horizon_days: int,
    now: Optional[datetime] = None,
) -> int:
    tz = ZoneInfo(calendar["timezone"])
    now = now or datetime.now(tz)
    try:
        day = date.fromisoformat(slot_date)
    except ValueError:
        raise BookingError(422, "Некорректная дата") from None
    slot_date = day.isoformat()  # fromisoformat принимает и «20261225» — храним единый вид
    today = now.astimezone(tz).date()
    if not today <= day < today + timedelta(days=horizon_days):
        raise BookingError(422, "Запись на эту дату не открыта")

    # Всё, от чего зависит решение, читаем внутри пишущей транзакции: так параллельная
    # запись или изменение расписания не вклиниваются между проверкой и вставкой.
    with transaction(conn):
        current = conn.execute("SELECT capacity FROM calendars WHERE id = ?", (calendar["id"],)).fetchone()
        window = load_working_hours(conn, calendar["id"]).get(day.weekday())
        if window is None or slot_time not in day_slots(*window):
            raise BookingError(422, "В это время запись не ведётся")
        if slot_start(day, slot_time, tz) <= now:
            raise BookingError(422, "Это время уже прошло")

        slot = (calendar["id"], slot_date, slot_time)
        already = conn.execute(
            "SELECT 1 FROM bookings WHERE calendar_id = ? AND slot_date = ? AND slot_time = ?"
            " AND status = 'active' AND client_id = ?",
            (*slot, client_id),
        ).fetchone()
        if already:
            raise BookingError(409, "Вы уже записаны на это время")
        taken = conn.execute(
            "SELECT COUNT(*) FROM bookings WHERE calendar_id = ? AND slot_date = ? AND slot_time = ?"
            " AND status = 'active'",
            slot,
        ).fetchone()[0]
        if taken >= current["capacity"]:
            raise BookingError(409, "Свободных мест на это время нет")

        cursor = conn.execute(
            "INSERT INTO bookings (calendar_id, client_id, slot_date, slot_time, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (calendar["id"], client_id, slot_date, slot_time, now_iso()),
        )
        booking_id = cursor.lastrowid
        enqueue_event(conn, "booking.created", booking_snapshot(conn, booking_id))
    return booking_id


def cancel_booking(
    conn: sqlite3.Connection,
    booking_id: int,
    client_id: int,
    now: Optional[datetime] = None,
) -> None:
    """Отмена своей будущей записи. Место освобождается сразу: занятость считается
    только по активным записям."""
    now = now or datetime.now(timezone.utc)
    with transaction(conn):
        row = conn.execute(
            BOOKING_SELECT + " WHERE b.id = ? AND b.client_id = ?", (booking_id, client_id)
        ).fetchone()
        if row is None:
            raise BookingError(404, "Запись не найдена")
        if row["status"] != "active":
            raise BookingError(409, "Запись уже отменена")
        if _starts_at(row) <= now:
            raise BookingError(409, "Прошедшую запись отменить нельзя")
        conn.execute(
            "UPDATE bookings SET status = 'cancelled', cancelled_at = ? WHERE id = ?",
            (now_iso(), booking_id),
        )
        enqueue_event(conn, "booking.cancelled", booking_snapshot(conn, booking_id))


def list_client_bookings(conn: sqlite3.Connection, client_id: int) -> list[dict]:
    """Все записи клиента, у любых администраторов."""
    now = datetime.now(timezone.utc)
    rows = conn.execute(
        BOOKING_SELECT + " WHERE b.client_id = ? ORDER BY b.slot_date, b.slot_time, b.id", (client_id,)
    ).fetchall()
    result = []
    for row in rows:
        item = booking_to_dict(row)
        item["can_cancel"] = row["status"] == "active" and _starts_at(row) > now
        result.append(item)
    return result


def list_calendar_bookings(conn: sqlite3.Connection, calendar: sqlite3.Row) -> list[dict]:
    """Активные записи администратора начиная с сегодняшнего дня."""
    today = calendar_now(calendar).date().isoformat()
    rows = conn.execute(
        BOOKING_SELECT
        + " WHERE b.calendar_id = ? AND b.status = 'active' AND b.slot_date >= ?"
        " ORDER BY b.slot_date, b.slot_time, b.id",
        (calendar["id"], today),
    ).fetchall()
    return [booking_to_dict(row) for row in rows]
