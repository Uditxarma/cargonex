from fastapi.testclient import TestClient

from tests.conftest import login, make_user

USERS = "/api/v1/users"


def test_only_admins_reach_users(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    make_user("acc@x.com", "accounting")
    make_user("a@x.com", "admin")
    login(client, "d@x.com")
    assert client.get(USERS).status_code == 403
    assert client.post(USERS, json={"email": "n@x.com", "full_name": "N"}).status_code == 403
    login(client, "acc@x.com")
    assert client.get(USERS).status_code == 403
    login(client, "a@x.com")
    assert client.get(USERS).status_code == 200


def test_invited_user_defaults_to_dispatcher_and_must_change_password(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    r = client.post(USERS, json={"email": " New@X.com", "full_name": " New Person "})
    assert r.status_code == 201
    body = r.json()
    assert (body["email"], body["full_name"], body["role"]) == (
        "new@x.com",
        "New Person",
        "dispatcher",
    )
    assert body["must_change_password"] is True
    assert client.post(USERS, json={"email": "new@x.com", "full_name": "Dup"}).status_code == 409

    login(client, "new@x.com", body["temporary_password"])
    assert client.get("/api/v1/auth/me").json()["must_change_password"] is True


def test_deactivating_a_user_ends_their_session(client: TestClient) -> None:
    admin = make_user("a@x.com", "admin")
    target = make_user("d@x.com", "dispatcher")
    other = TestClient(client.app, headers={"X-Requested-With": "cargonex"})
    login(other, "d@x.com")

    login(client, "a@x.com")
    r = client.patch(f"{USERS}/{target.id}", json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False

    assert other.get("/api/v1/auth/me").status_code == 401
    assert other.post("/api/v1/auth/refresh").status_code == 401
    # And an admin cannot lock themselves out.
    assert client.patch(f"{USERS}/{admin.id}", json={"is_active": False}).status_code == 400
    assert client.patch(f"{USERS}/{admin.id}", json={"role": "dispatcher"}).status_code == 400


def test_role_change_and_reset_password(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    target = make_user("d@x.com", "dispatcher")
    login(client, "a@x.com")
    r = client.patch(f"{USERS}/{target.id}", json={"role": "accounting"})
    assert r.json()["role"] == "accounting"
    assert client.patch(f"{USERS}/{target.id}", json={"role": "boss"}).status_code == 422

    r = client.post(f"{USERS}/{target.id}/reset-password")
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    login(client, "d@x.com", r.json()["temporary_password"])
