from __future__ import annotations

import os

os.environ.update(
    {
        "APP_ENV": "test",
        "SECRET_KEY": "test-secret-key-for-nazar",
        "DATABASE_URL": "sqlite:///./test_nazar.db",
        "SCHEDULER_ENABLED": "false",
        "SERPAPI_API_KEY": "",
        "YOU_API_KEY": "",
        # Explicit openai with no key keeps the default test run offline.
        # Ollama-specific tests monkeypatch the settings to a local provider.
        "LLM_PROVIDER": "openai",
        "LLM_BASE_URL": "https://api.openai.com/v1",
        "LLM_MODEL": "gpt-4o-mini",
        "LLM_API_KEY": "",
        "RATE_LIMIT_PER_MINUTE": "10000",
        "INTERNAL_API_TOKEN": "",
        "LYZR_ENABLED": "false",
        "LYZR_API_KEY": "",
        "BAND_ENABLED": "false",
        "BAND_SCOUT_API_KEY": "",
        "BAND_VERIFIER_API_KEY": "",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402,F401
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.security import get_workspace_user, rate_limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.ws_manager import ws_manager  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    rate_limiter.reset()
    ws_manager.reset()
    yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _create_user(db, email: str = "asha@example.com", name: str = "Asha") -> dict:
    user = User(name=name, email=email, password_hash="disabled")
    db.add(user)
    db.commit()
    db.refresh(user)
    return {
        "token": "",
        "user": {"id": user.id, "name": user.name, "email": user.email},
        "headers": {},
    }


@pytest.fixture
def user_a(db):
    user = get_workspace_user(db)
    user.name = "Asha"
    user.email = "asha@example.com"
    db.commit()
    db.refresh(user)
    return {
        "token": "",
        "user": {"id": user.id, "name": user.name, "email": user.email},
        "headers": {},
    }


@pytest.fixture
def user_b(db):
    return _create_user(db, "ravi@example.com", "Ravi")
