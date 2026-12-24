from fastapi import APIRouter

from ..deps import Db
from ..security import CurrentUser
from ..services import booking_snapshot, cancel_booking, list_client_bookings

router = APIRouter(prefix="/api/my", tags=["client"])


@router.get("/bookings")
def my_bookings(conn: Db, user: CurrentUser):
    return list_client_bookings(conn, user["id"])


@router.post("/bookings/{booking_id}/cancel")
def cancel_my_booking(booking_id: int, conn: Db, user: CurrentUser):
    cancel_booking(conn, booking_id, user["id"])
    return booking_snapshot(conn, booking_id)
