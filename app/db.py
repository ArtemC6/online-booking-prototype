import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def now_iso() -> str:
    """Текущее время UTC в ISO 8601. Строки одного формата можно сравнивать в SQL как текст."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: str) -> sqlite3.Connection:
    # isolation_level=None — автокоммит; транзакции открываем явно через transaction().
    # check_same_thread=False: FastAPI может выполнить зависимость и обработчик в разных
    # потоках пула, но соединение всё равно используется одним запросом за раз.
    conn = sqlite3.connect(db_path, timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str) -> None:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    finally:
        conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """Пишущая транзакция.

    BEGIN IMMEDIATE сразу берёт блокировку на запись: параллельные записи на один слот
    выполняются по очереди, поэтому «проверить свободные места → вставить запись»
    не может разойтись между двумя запросами.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
