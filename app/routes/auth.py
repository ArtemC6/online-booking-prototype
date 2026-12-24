import logging
import sqlite3
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..db import now_iso
from ..deps import AppSettings, Db
from ..security import (
    SESSION_COOKIE,
    CurrentUser,
    check_code,
    create_session,
    delete_session,
    normalize_phone,
    user_out,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])
logger = logging.getLogger(__name__)


class PhoneIn(BaseModel):
    phone: str = Field(max_length=32)


class VerifyIn(PhoneIn):
    code: str = Field(max_length=10)
    # Нужны только при первом входе с этим номером (регистрация).
    first_name: Optional[str] = Field(default=None, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)


def _normalized(raw: str) -> str:
    try:
        return normalize_phone(raw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _find_user(conn: sqlite3.Connection, phone: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()


@router.post("/request-code")
def request_code(body: PhoneIn):
    phone = _normalized(body.phone)
    # В рабочей версии здесь отправка SMS через провайдера и лимит попыток на номер.
    logger.info("Запрошен код подтверждения для %s (тестовый режим, SMS не отправляется)", phone)
    return {"phone": phone}


@router.post("/verify")
def verify(body: VerifyIn, response: Response, conn: Db, settings: AppSettings):
    phone = _normalized(body.phone)
    if not check_code(body.code, settings):
        raise HTTPException(status_code=400, detail="Неверный код подтверждения")

    user = _find_user(conn, phone)
    if user is None:
        first_name = (body.first_name or "").strip()
        last_name = (body.last_name or "").strip()
        if not first_name or not last_name:
            raise HTTPException(status_code=404, detail="Номер не зарегистрирован — укажите имя и фамилию")
        # OR IGNORE: два одновременных подтверждения одного нового номера не дадут ошибку уникальности.
        conn.execute(
            "INSERT OR IGNORE INTO users (phone, first_name, last_name, created_at) VALUES (?, ?, ?, ?)",
            (phone, first_name, last_name, now_iso()),
        )
        user = _find_user(conn, phone)

    token = create_session(conn, user["id"], settings)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_days * 24 * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return user_out(user)


@router.post("/logout")
def logout(request: Request, response: Response, conn: Db):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        delete_session(conn, token)
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: CurrentUser):
    return user_out(user)
