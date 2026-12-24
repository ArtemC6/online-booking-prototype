"""Телефон, код подтверждения и сессии."""
import hashlib
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional

from fastapi import Depends, HTTPException, Request

from .config import Settings
from .db import now_iso
from .deps import Db

SESSION_COOKIE = "session"


def normalize_phone(raw: str) -> str:
    """Приводит номер к виду +79991234567, чтобы «8 999…» и «+7 999…» были одним пользователем."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10 and digits.startswith("9"):
        digits = "7" + digits
    if not 11 <= len(digits) <= 15:
        raise ValueError("Некорректный номер телефона")
    return "+" + digits


def check_code(code: str, settings: Settings) -> bool:
    return secrets.compare_digest(code.strip().encode(), settings.test_otp_code.encode())


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn: sqlite3.Connection, user_id: int, settings: Settings) -> str:
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.session_days)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
        (hash_token(token), user_id, expires_at.isoformat(timespec="seconds")),
    )
    return token


def delete_session(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))


def get_optional_user(request: Request, conn: Db) -> Optional[sqlite3.Row]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return conn.execute(
        """
        SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ? AND s.expires_at > ?
        """,
        (hash_token(token), now_iso()),
    ).fetchone()


def get_current_user(
    user: Annotated[Optional[sqlite3.Row], Depends(get_optional_user)],
) -> sqlite3.Row:
    if user is None:
        raise HTTPException(status_code=401, detail="Требуется вход по номеру телефона")
    return user


OptionalUser = Annotated[Optional[sqlite3.Row], Depends(get_optional_user)]
CurrentUser = Annotated[sqlite3.Row, Depends(get_current_user)]


def user_out(user: sqlite3.Row) -> dict:
    return {
        "id": user["id"],
        "phone": user["phone"],
        "first_name": user["first_name"],
        "last_name": user["last_name"],
    }
