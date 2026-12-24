from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.schedule import day_slots, slot_start
from app.security import normalize_phone


def test_day_slots_contain_only_whole_hours():
    assert day_slots("10:00", "13:00") == ["10:00", "11:00", "12:00"]
    assert day_slots("10:30", "12:00") == ["10:30"]
    assert day_slots("10:00", "10:30") == []
    assert day_slots("18:00", "09:00") == []


def test_slot_start_uses_calendar_timezone():
    start = slot_start(date(2026, 1, 10), "10:00", ZoneInfo("Europe/Moscow"))
    assert start.utcoffset() == timedelta(hours=3)


@pytest.mark.parametrize("raw", ["+7 999 123-45-67", "8 (999) 123-45-67", "9991234567"])
def test_phone_is_normalized(raw):
    assert normalize_phone(raw) == "+79991234567"


def test_bad_phone_is_rejected():
    with pytest.raises(ValueError):
        normalize_phone("12345")
