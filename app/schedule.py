"""Чистые функции расписания: без базы и без текущего времени внутри."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

SLOT_MINUTES = 60


def parse_hhmm(value: str) -> time:
    return datetime.strptime(value, "%H:%M").time()


def day_slots(start: str, end: str) -> list[str]:
    """Начала 60-минутных слотов, которые целиком помещаются в интервал [start, end]."""
    step = timedelta(minutes=SLOT_MINUTES)
    current = datetime.combine(date.min, parse_hhmm(start))
    finish = datetime.combine(date.min, parse_hhmm(end))
    slots = []
    while current + step <= finish:
        slots.append(current.strftime("%H:%M"))
        current += step
    return slots


def upcoming_days(today: date, horizon_days: int) -> list[date]:
    return [today + timedelta(days=offset) for offset in range(horizon_days)]


def slot_start(slot_date: date, slot_time: str, tz: ZoneInfo) -> datetime:
    """Момент начала слота с учётом часового пояса календаря."""
    return datetime.combine(slot_date, parse_hhmm(slot_time), tzinfo=tz)
