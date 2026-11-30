from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import hash_token
from app.models import User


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
