from fastapi.testclient import TestClient

from tests.conftest import login, make_company, make_user

USERS = "/api/v1/users"


def test_only_admins_reach_users(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    make_user("acc@x.com", "accounts")
    make_user("a@x.com", "admin")
    login(client, "d@x.com")
    assert client.get(USERS).status_code == 403
    assert client.post(USERS, json={"email": "n@x.com", "full_name": "N"}).status_code == 403
    login(client, "acc@x.com")
    assert client.get(USERS).status_code == 403
    login(client, "a@x.com")
    assert client.get(USERS).status_code == 200


def test_admin_sees_and_changes_only_their_own_company(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    other = make_user("b@other.com", "dispatcher", company=make_company("Other Co"))
    login(client, "a@x.com")
    assert [u["email"] for u in client.get(USERS).json()] == ["a@x.com"]
    assert client.patch(f"{USERS}/{other.id}", json={"is_active": False}).status_code == 404
    assert client.post(f"{USERS}/{other.id}/reset-password").status_code == 404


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
    assert body["must_change_password"] is True and body["company"]["name"] == "Test Co"
    assert client.post(USERS, json={"email": "new@x.com", "full_name": "Dup"}).status_code == 409
    # An admin cannot make platform owners.
    r = client.post(USERS, json={"email": "s@x.com", "full_name": "S", "role": "super_admin"})
    assert r.status_code == 422

    login(client, "new@x.com", body["temporary_password"])
    assert client.get("/api/v1/auth/me").json()["must_change_password"] is True


def test_a_company_has_exactly_one_admin(client: TestClient) -> None:
    boss = make_user("a@x.com", "admin")
    staff = make_user("d@x.com", "dispatcher", company=boss.company)
    login(client, "a@x.com")
    # No second admin, however it is asked for.
    r = client.post(USERS, json={"email": "b2@x.com", "full_name": "B2", "role": "admin"})
    assert r.status_code == 422
    assert client.patch(f"{USERS}/{staff.id}", json={"role": "admin"}).status_code == 422
    # The admin cannot be demoted or deactivated (not even by themselves).
    assert client.patch(f"{USERS}/{boss.id}", json={"role": "dispatcher"}).status_code == 400
    assert client.patch(f"{USERS}/{boss.id}", json={"is_active": False}).status_code == 400
    # Other roles can still be changed between staff roles.
    r = client.patch(f"{USERS}/{staff.id}", json={"role": "accounts"})
    assert r.status_code == 200 and r.json()["role"] == "accounts"


def test_plan_user_limit(client: TestClient) -> None:
    company = make_company("Small Co", max_users=2)
    make_user("a@small.com", "admin", company=company)
    login(client, "a@small.com")
    r = client.post(USERS, json={"email": "d@small.com", "full_name": "D"})
    assert r.status_code == 201
    second = r.json()
    r = client.post(USERS, json={"email": "e@small.com", "full_name": "E"})
    assert r.status_code == 409 and "2 active users" in r.json()["detail"]
    # Freeing a seat makes room; reactivating needs a seat again.
    assert client.patch(f"{USERS}/{second['id']}", json={"is_active": False}).status_code == 200
    assert client.post(USERS, json={"email": "e@small.com", "full_name": "E"}).status_code == 201
    assert client.patch(f"{USERS}/{second['id']}", json={"is_active": True}).status_code == 409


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
    r = client.patch(f"{USERS}/{target.id}", json={"role": "accounts"})
    assert r.json()["role"] == "accounts"
    assert client.patch(f"{USERS}/{target.id}", json={"role": "boss"}).status_code == 422

    r = client.post(f"{USERS}/{target.id}/reset-password")
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    login(client, "d@x.com", r.json()["temporary_password"])
