from tests.conftest import login


async def test_login_success(client):
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@pharmafin.dev", "password": "PharmaFin@123"},
    )
    assert resp.status_code == 200
    assert "access_token" in resp.json()


async def test_login_bad_password(client):
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@pharmafin.dev", "password": "wrong-password"},
    )
    assert resp.status_code == 401


async def test_login_unknown_email(client):
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@pharmafin.dev", "password": "PharmaFin@123"},
    )
    assert resp.status_code == 401


async def test_me_requires_auth(client):
    resp = await client.get("/api/v1/me")
    assert resp.status_code == 401


async def test_me_returns_role_and_branch_scope(client):
    headers = await login(client, "admin@pharmafin.dev")
    resp = await client.get("/api/v1/me", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["email"] == "admin@pharmafin.dev"
    assert "ADMIN" in body["role_codes"]
    assert body["is_cross_branch"] is True
