import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings
from .db import init_db
from .routes import admin, auth, mock, my, public
from .services import BookingError
from .webhooks import run_worker

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    stop = asyncio.Event()
    worker = asyncio.create_task(run_worker(settings, stop)) if settings.webhook_worker_enabled else None
    yield
    stop.set()
    if worker is not None:
        await worker


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    """Фабрика приложения: uvicorn app.main:create_app --factory; в тестах — со своими настройками."""
    settings = settings or Settings.from_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    init_db(settings.db_path)

    app = FastAPI(title="Сервис онлайн-записи", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.mock_failure = False

    @app.exception_handler(BookingError)
    async def booking_error_handler(request: Request, exc: BookingError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    for router in (auth.router, admin.router, public.router, my.router):
        app.include_router(router)
    if settings.enable_mock:
        app.include_router(mock.router)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    pages = {"/": "index.html", "/admin": "admin.html", "/my": "my.html", "/c/{slug}": "book.html"}
    if settings.enable_mock:
        pages["/mock"] = "mock.html"
    for path, filename in pages.items():
        app.add_api_route(path, _page(filename), methods=["GET"], include_in_schema=False)
    return app


def _page(filename: str):
    path = STATIC_DIR / filename

    async def handler():
        return FileResponse(path)

    return handler
