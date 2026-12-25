"""Existing account changes from the admin console preserve credentials and groups."""
import json
from test_registry import client, AuthedClient, _invite_and_activate


def test_console_access_round_trip(client):
    token, uid = _invite_and_activate(client, client._client, "operator", [], role="user")
    device = AuthedClient(client._client, token)
    login = client._client.post("/api/v1/auth/login", json=dict(username="operator", password="test123"))
    session = AuthedClient(client._client, login.json()["token"])
    path = f"/api/v1/users/{uid}"
    initial = client.get(path).json()
    base = json.loads(initial["scopes"])
    check = "/api/v1/auth/verify?scope=admin"
    assert device.patch(path, json=dict(role="admin", scopes=["*"])).status_code == 403
    for role, scopes, expected in [("admin", base + ["*"], 200), ("user", base, 403)]:
        result = client.patch(path, json=dict(role=role, scopes=scopes, rotate_token=False))
        assert result.json()["token_rotated"] is False
        updated = client.get(path).json()
        assert updated["role"] == role and json.loads(updated["scopes"]) == scopes
        assert updated["groups"] == initial["groups"]
        for account in (device, session):
            assert account.get(check).status_code == expected
            assert account.get("/api/v1/auth/verify").json()["user_id"] == uid
