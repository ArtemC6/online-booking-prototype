import sqlite3
from typing import Annotated, Iterator

from fastapi import Depends, Request

from .config import Settings
from .db import connect


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    """Своё соединение на каждый запрос; закрывается после ответа."""
    conn = connect(request.app.state.settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


AppSettings = Annotated[Settings, Depends(get_settings)]
Db = Annotated[sqlite3.Connection, Depends(get_db)]
