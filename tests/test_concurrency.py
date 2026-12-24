import threading

from app.db import connect
from app.services import BookingError, create_booking, get_calendar_by_slug
from tests.helpers import login, new_admin, tomorrow

CLIENTS = 10
CAPACITY = 3


def test_parallel_bookings_never_exceed_capacity(new_client, settings):
    _, created = new_admin(new_client, booking_format="group", capacity=CAPACITY)
    client_ids = [login(new_client(), f"+7999100000{index}")["id"] for index in range(CLIENTS)]

    conn = connect(settings.db_path)
    calendar = get_calendar_by_slug(conn, created["slug"])
    conn.close()

    day = tomorrow()
    barrier = threading.Barrier(CLIENTS)
    outcomes = []
    lock = threading.Lock()

    def try_to_book(client_id):
        # У каждого потока своё соединение — как у отдельных запросов к серверу.
        thread_conn = connect(settings.db_path)
        try:
            barrier.wait()
            create_booking(thread_conn, calendar, client_id, day, "10:00", settings.booking_horizon_days)
            outcome = "booked"
        except BookingError:
            outcome = "rejected"
        finally:
            thread_conn.close()
        with lock:
            outcomes.append(outcome)

    threads = [threading.Thread(target=try_to_book, args=(client_id,)) for client_id in client_ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert outcomes.count("booked") == CAPACITY
    assert outcomes.count("rejected") == CLIENTS - CAPACITY

    conn = connect(settings.db_path)
    try:
        active = conn.execute(
            "SELECT COUNT(*) FROM bookings WHERE status = 'active' AND slot_date = ? AND slot_time = '10:00'",
            (day,),
        ).fetchone()[0]
    finally:
        conn.close()
    assert active == CAPACITY
