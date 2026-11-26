"""Tests run against a real Postgres: `<your database>_test`, created and migrated on first use."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import settings

_url = make_url(settings.database_url)
_test_url = _url.set(database=f"{_url.database}_test")
with create_engine(_url.set(database="postgres"), isolation_level="AUTOCOMMIT").connect() as c:
    if not c.scalar(
        text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": _test_url.database}
    ):
        c.execute(text(f'CREATE DATABASE "{_test_url.database}"'))
# Must happen before app.db is imported, which builds the engine from this setting.
settings.database_url = _test_url.render_as_string(hide_password=False)

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    backend = Path(__file__).parent.parent
    cfg = Config(backend / "alembic.ini")
    cfg.set_main_option("script_location", str(backend / "alembic"))
    command.upgrade(cfg, "head")  # also proves the migration matches what the code expects


@pytest.fixture(autouse=True)
def _clean_tables() -> None:
    with engine.begin() as c:
        for table in reversed(Base.metadata.sorted_tables):
            c.execute(table.delete())


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app, headers={"X-Requested-With": "cargonex"}) as c:
        yield c


def make_user(
    email: str, role: str = "dispatcher", *, must_change: bool = False, password: str = PASSWORD
) -> User:
    with SessionLocal() as db:
        user = User(
            email=email,
            full_name=email.split("@")[0].title(),
            role=role,
            password_hash=hash_password(password),
            must_change_password=must_change,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def login(client: TestClient, email: str, password: str = PASSWORD) -> None:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
