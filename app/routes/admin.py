from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from ..deps import Db
from ..schedule import day_slots, parse_hhmm
from ..security import CurrentUser
from ..services import calendar_settings, get_calendar_by_owner, list_calendar_bookings, save_calendar

router = APIRouter(prefix="/api/admin", tags=["admin"])


class WorkingDay(BaseModel):
    weekday: int = Field(ge=0, le=6, description="0 — понедельник, 6 — воскресенье")
    start: str = Field(examples=["10:00"])
    end: str = Field(examples=["19:00"])

    @field_validator("start", "end")
    @classmethod
    def valid_time(cls, value: str) -> str:
        try:
            return parse_hhmm(value).strftime("%H:%M")
        except ValueError:
            raise ValueError("Время указывается в формате ЧЧ:ММ") from None

    @model_validator(mode="after")
    def has_slots(self) -> "WorkingDay":
        if not day_slots(self.start, self.end):
            raise ValueError("Рабочий интервал должен вмещать хотя бы одно занятие на 60 минут")
        return self


class CalendarIn(BaseModel):
    business_name: Optional[str] = Field(default=None, max_length=200)
    booking_format: Literal["individual", "group"]
    capacity: int = Field(default=1, ge=1, le=500)
    timezone: str = "Europe/Moscow"
    working_days: list[WorkingDay] = Field(min_length=1, max_length=7)

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except Exception:  # ZoneInfoNotFoundError, ValueError и т. п. — для пользователя одно и то же
            raise ValueError("Неизвестный часовой пояс") from None
        return value

    @model_validator(mode="after")
    def check_format(self) -> "CalendarIn":
        weekdays = [day.weekday for day in self.working_days]
        if len(weekdays) != len(set(weekdays)):
            raise ValueError("День недели указан дважды")
        if self.booking_format == "individual":
            self.capacity = 1
        elif self.capacity < 2:
            raise ValueError("Для группового формата укажите не меньше 2 участников")
        return self


@router.get("/calendar")
def get_calendar(conn: Db, user: CurrentUser):
    calendar = get_calendar_by_owner(conn, user["id"])
    if calendar is None:
        raise HTTPException(status_code=404, detail="Календарь ещё не настроен")
    return calendar_settings(conn, calendar)


@router.put("/calendar")
def put_calendar(body: CalendarIn, conn: Db, user: CurrentUser):
    business_name = (body.business_name or "").strip() or None
    save_calendar(
        conn,
        user["id"],
        business_name=business_name,
        booking_format=body.booking_format,
        capacity=body.capacity,
        timezone_name=body.timezone,
        working_days=[(day.weekday, day.start, day.end) for day in body.working_days],
    )
    return calendar_settings(conn, get_calendar_by_owner(conn, user["id"]))


@router.get("/bookings")
def get_bookings(conn: Db, user: CurrentUser):
    calendar = get_calendar_by_owner(conn, user["id"])
    if calendar is None:
        return []
    return list_calendar_bookings(conn, calendar)
