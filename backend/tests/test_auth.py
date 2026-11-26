import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.cli import create_admin
from app.db import SessionLocal
from app.models.user import AuditLog, User
from app.security import REFRESH_COOKIE
from tests.conftest import PASSWORD, login, make_user

LOGIN = "/api/v1/auth/login"


def test_five_wrong_passwords_lock_the_account(client: TestClient) -> None:
    make_user("d@x.com")
    for _ in range(5):
        r = client.post(LOGIN, json={"email": "d@x.com", "password": "wrong-password!"})
        assert r.status_code == 401
    r = client.post(LOGIN, json={"email": "d@x.com", "password": PASSWORD})
    assert r.status_code == 423
    assert "locked" in r.json()["detail"]


def test_unknown_email_gets_the_same_message_as_a_wrong_password(client: TestClient) -> None:
    make_user("d@x.com")
    wrong = client.post(LOGIN, json={"email": "d@x.com", "password": "nope-nope-nope"})
    unknown = client.post(LOGIN, json={"email": "ghost@x.com", "password": "nope-nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Invalid email or password."}


def test_login_is_case_insensitive_and_audited(client: TestClient) -> None:
    make_user("d@x.com")
    login(client, "  D@X.com ")
    assert client.get("/api/v1/auth/me").json()["email"] == "d@x.com"
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog.action).where(AuditLog.action == "login_success"))


def test_missing_csrf_header_is_rejected(client: TestClient) -> None:
    make_user("d@x.com")
    r = client.post(LOGIN, json={"email": "d@x.com", "password": PASSWORD},
                    headers={"X-Requested-With": ""})  # fmt: skip
    assert r.status_code == 403


def test_refresh_token_cannot_be_reused_after_rotation(client: TestClient) -> None:
    make_user("d@x.com")
    login(client, "d@x.com")
    old = client.cookies.get(REFRESH_COOKIE)
    assert client.post("/api/v1/auth/refresh").status_code == 200
    new = client.cookies.get(REFRESH_COOKIE)
    assert new and new != old

    client.cookies.set(REFRESH_COOKIE, old or "", path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401
    # Reuse means theft: the newer token is revoked as well.
    client.cookies.set(REFRESH_COOKIE, new, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_logout_revokes_the_refresh_token(client: TestClient) -> None:
    make_user("d@x.com")
    login(client, "d@x.com")
    token = client.cookies.get(REFRESH_COOKIE) or ""
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.set(REFRESH_COOKIE, token, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_must_change_password_user_is_blocked_until_they_change_it(client: TestClient) -> None:
    make_user("a@x.com", "admin", must_change=True)
    login(client, "a@x.com")
    assert client.get("/api/v1/auth/me").status_code == 200  # the UI needs to know who they are
    assert client.get("/api/v1/users").status_code == 403

    change = "/api/v1/auth/change-password"
    weak = client.post(change, json={"current_password": PASSWORD, "new_password": "short"})
    assert weak.status_code == 400
    common = client.post(
        change, json={"current_password": PASSWORD, "new_password": "Password1234"}
    )
    assert common.status_code == 400
    ok = client.post(
        change, json={"current_password": PASSWORD, "new_password": "a-much-better-one"}
    )
    assert ok.status_code == 200 and ok.json()["must_change_password"] is False
    assert client.get("/api/v1/users").status_code == 200


def test_unauthenticated_requests_get_401(client: TestClient) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/users").status_code == 401


def test_validation_errors_use_the_one_error_shape(client: TestClient) -> None:
    r = client.post(LOGIN, json={"email": "d@x.com"})
    assert r.status_code == 422
    assert r.json()["field_errors"] == {"password": "Field required"}


def test_create_admin_cli(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    monkeypatch.setattr("app.cli.getpass", lambda _: "a-strong-admin-pass")
    create_admin("Boss@X.com", "The Boss")
    with SessionLocal() as db:
        user = db.scalars(select(User)).one()
    assert (user.email, user.role, user.must_change_password) == ("boss@x.com", "admin", False)
    login(client, "boss@x.com", "a-strong-admin-pass")

    with pytest.raises(SystemExit):  # duplicate email
        create_admin("boss@x.com", "Again")
    monkeypatch.setattr("app.cli.getpass", lambda _: "short")
    with pytest.raises(SystemExit):
        create_admin("other@x.com", "Other")
