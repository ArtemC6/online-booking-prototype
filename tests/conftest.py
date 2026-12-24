import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    # Отдельная база на каждый тест; фоновый воркер выключен — доставку вызываем явно.
    return Settings(db_path=str(tmp_path / "test.sqlite3"), webhook_worker_enabled=False)


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def new_client(app):
    """Каждый клиент — отдельный «браузер» со своими cookie, то есть отдельный пользователь."""
    return lambda: TestClient(app)
