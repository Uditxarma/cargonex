"""Tests need no database server: they run on a throwaway SQLite file, built from the same
models as db-setup.sql. Set TEST_DATABASE_URL to run them against PostgreSQL instead (an
empty database: every table in it is dropped and recreated)."""

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

# Must happen before anything imports app.config / app.db, which read DATABASE_URL.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", f"sqlite:///{Path(tempfile.mkdtemp()) / 'cargonex-test.db'}"
)
os.environ["APP_ENV"] = "development"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.company import Company  # noqa: E402
from app.models.user import User  # noqa: E402
from app.security import COMPANY_HEADER, hash_password  # noqa: E402

PASSWORD = "correct horse battery"
DEFAULT_COMPANY = "Test Co"


def _pdf_available() -> bool:
    try:
        from weasyprint import HTML

        HTML(string="<p>x</p>").write_pdf()
        return True
    except Exception:  # noqa: BLE001 - missing pango/GTK (e.g. Windows without GTK)
        return False


requires_pdf = pytest.mark.skipif(not _pdf_available(), reason="WeasyPrint system libs missing")


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@pytest.fixture(autouse=True)
def _clean_tables() -> None:
    with engine.begin() as c:
        for table in reversed(Base.metadata.sorted_tables):
            c.execute(table.delete())


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app, headers={"X-Requested-With": "cargonex"}) as c:
        yield c


def make_company(name: str = DEFAULT_COMPANY, **fields: object) -> Company:
    with SessionLocal() as db:
        company = db.scalar(select(Company).where(Company.name == name))
        if company is None:
            company = Company(name=name, **fields)
            db.add(company)
            db.commit()
            db.refresh(company)
        return company


def make_user(
    email: str,
    role: str = "dispatcher",
    *,
    company: Company | None = None,
    must_change: bool = False,
    password: str = PASSWORD,
) -> User:
    """A user in `company` (default: the shared "Test Co"); super admins have no company."""
    if role != "super_admin" and company is None:
        company = make_company()
    with SessionLocal() as db:
        user = User(
            email=email,
            full_name=email.split("@")[0].title(),
            role=role,
            company_id=company.id if company else None,
            password_hash=hash_password(password),
            must_change_password=must_change,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def login(client: TestClient, email: str, password: str = PASSWORD) -> None:
    client.headers.pop(COMPANY_HEADER, None)
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text


def open_company(client: TestClient, company: Company | str) -> None:
    """As the super admin, act inside a company (what the company switcher does)."""
    client.headers[COMPANY_HEADER] = str(company.id if isinstance(company, Company) else company)
