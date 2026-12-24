import sqlite3

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..deps import AppSettings, Db
from ..security import CurrentUser, OptionalUser
from ..services import booking_snapshot, build_calendar_view, create_booking, get_calendar_by_slug

router = APIRouter(prefix="/api/calendars", tags=["public"])


class BookingIn(BaseModel):
    date: str = Field(examples=["2026-12-25"])
    time: str = Field(examples=["10:00"])


def _calendar_or_404(conn: sqlite3.Connection, slug: str) -> sqlite3.Row:
    calendar = get_calendar_by_slug(conn, slug)
    if calendar is None:
        raise HTTPException(status_code=404, detail="Календарь не найден")
    return calendar


@router.get("/{slug}")
def get_schedule(slug: str, conn: Db, settings: AppSettings, user: OptionalUser):
    calendar = _calendar_or_404(conn, slug)
    viewer_id = user["id"] if user is not None else None
    return build_calendar_view(conn, calendar, settings.booking_horizon_days, viewer_id)


@router.post("/{slug}/bookings", status_code=201)
def book_slot(slug: str, body: BookingIn, conn: Db, settings: AppSettings, user: CurrentUser):
    calendar = _calendar_or_404(conn, slug)
    booking_id = create_booking(
        conn, calendar, user["id"], body.date, body.time, settings.booking_horizon_days
    )
    return booking_snapshot(conn, booking_id)
