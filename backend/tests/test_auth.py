import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import hash_token
from app.models import User
from app.routers import auth


def test_device_token_issued_and_stored_hashed(client: TestClient, db: Session) -> None:
    response = client.post("/auth/device")
    assert response.status_code == 201
    body = response.json()
    assert body["token"]
    user = db.scalar(select(User).where(User.id == body["user_id"]))
    assert user is not None
    assert user.device_token == hash_token(body["token"])
    assert user.device_token != body["token"]


def test_each_call_creates_new_user(client: TestClient) -> None:
    first = client.post("/auth/device").json()
    second = client.post("/auth/device").json()
    assert first["user_id"] != second["user_id"]
    assert first["token"] != second["token"]


def test_invite_code_required_when_configured(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(_env_file=None, invite_code="도시락-code")
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    for response in (
        client.post("/auth/device"),
        client.post("/auth/device", json={"invite_code": "wrong"}),
    ):
        assert response.status_code == 403
        assert response.json() == {"detail": "초대 코드를 확인해 주세요."}
    assert db.scalar(select(User.id)) is None
    response = client.post("/auth/device", json={"invite_code": "도시락-code"})
    assert response.status_code == 201 and response.json()["token"]


def test_registration_limit_counts_failures_per_ip_and_resets(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(_env_file=None, invite_code="test-code", railway_environment_id="railway")
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    now = 100.0
    monkeypatch.setattr(auth, "monotonic", lambda: now)
    original_ip = {"X-Real-IP": "192.0.2.1"}
    for _ in range(10):
        assert client.post("/auth/device", headers=original_ip).status_code == 403
    payload = {"invite_code": "test-code"}
    blocked = client.post("/auth/device", json=payload, headers=original_ip)
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == "60"
    other = client.post("/auth/device", json=payload, headers={"X-Real-IP": "192.0.2.2"})
    assert other.status_code == 201
    now += 60
    assert client.post("/auth/device", json=payload, headers=original_ip).status_code == 201


def test_missing_token_is_401(client: TestClient) -> None:
    response = client.put("/auth/push-token", json={"expo_push_token": "ExponentPushToken[x]"})
    assert response.status_code == 401


def test_invalid_token_is_401(client: TestClient) -> None:
    response = client.put(
        "/auth/push-token",
        json={"expo_push_token": "ExponentPushToken[x]"},
        headers={"Authorization": "Bearer wrong"},
    )
    assert response.status_code == 401


def test_push_token_saved_for_current_user(client: TestClient, db: Session) -> None:
    body = client.post("/auth/device").json()
    response = client.put(
        "/auth/push-token",
        json={"expo_push_token": "ExponentPushToken[abc]"},
        headers={"Authorization": f"Bearer {body['token']}"},
    )
    assert response.status_code == 204
    user = db.get(User, body["user_id"])
    assert user is not None
    db.refresh(user)
    assert user.expo_push_token == "ExponentPushToken[abc]"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_me_returns_user_and_rejects_unknown(client: TestClient) -> None:
    body = client.post("/auth/device").json()
    assert client.get("/auth/me", headers=_auth(body["token"])).json() == {
        "user_id": body["user_id"]
    }
    assert client.get("/auth/me", headers=_auth("nope")).status_code == 401


def test_push_token_moves_to_latest_user(client: TestClient, db: Session) -> None:
    old = client.post("/auth/device").json()
    new = client.post("/auth/device").json()
    push = {"expo_push_token": "ExponentPushToken[same-phone]"}
    assert client.put("/auth/push-token", json=push, headers=_auth(old["token"])).status_code == 204
    assert client.put("/auth/push-token", json=push, headers=_auth(new["token"])).status_code == 204
    db.expire_all()
    assert db.get(User, old["user_id"]).expo_push_token is None  # type: ignore[union-attr]
    assert db.get(User, new["user_id"]).expo_push_token == push["expo_push_token"]  # type: ignore[union-attr]


def test_admin_reissue_reconnects_old_user(client: TestClient, db: Session) -> None:
    from app.admin import devices

    old = client.post("/auth/device").json()
    client.post("/auth/device")
    rows = devices.list_users(db)
    assert [r["user_id"] for r in rows][-2:] == [old["user_id"], old["user_id"] + 1]
    assert {"created_at", "push", "agents", "records"} <= set(rows[0])

    code = devices.reissue(db, old["user_id"])
    assert client.get("/auth/me", headers=_auth(old["token"])).status_code == 401
    assert client.get("/auth/me", headers=_auth(code)).json() == {"user_id": old["user_id"]}
    with pytest.raises(SystemExit):
        devices.reissue(db, 999_999)
