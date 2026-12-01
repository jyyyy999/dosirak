"""recurring_reminder 테스트 도우미: 에이전트 생성, 기기 인증, 고정 시각."""

import copy
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient

from app.engine.block import SEOUL

# 2026-11-30 월요일 12:00 서울 = 03:00 UTC
NOW = datetime(2026, 11, 30, 3, 0, tzinfo=UTC)

MEDS_COLLECTION: dict[str, Any] = {
    "key": "meds",
    "name": "복용 기록",
    "fields": [
        {"key": "taken", "label": "복용", "type": "bool"},
        {"key": "memo", "label": "메모", "type": "text"},
    ],
    "display": {"primary_field": "memo", "summaries": []},
}

DONE_ACTION: dict[str, Any] = {
    "id": "done",
    "label": "먹었어요",
    "record": {"collection": "meds", "data": {"taken": True}},
}


def seoul(month: int, day: int, hour: int = 0, minute: int = 0, year: int = 2026) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=SEOUL)


def schedule(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"time": "09:00", "title": "약 먹을 시간", "body": "아침 약"}
    base.update(overrides)
    return base


def reminder_config(
    schedules: list[dict[str, Any]] | None = None, days_ahead: int = 3, **overrides: Any
) -> dict[str, Any]:
    config: dict[str, Any] = {
        "name": "복약 알림",
        "triggers": [{"type": "manual_input", "accepts": []}],
        "steps": [
            {
                "block": "recurring_reminder",
                "config": {
                    "schedules": schedules or [schedule(actions=[copy.deepcopy(DONE_ACTION)])],
                    "days_ahead": days_ahead,
                },
            }
        ],
        "outputs": [],
        "collections": [copy.deepcopy(MEDS_COLLECTION)],
    }
    config.update(overrides)
    return config


class Device:
    """익명 기기 하나(= 사용자 한 명)."""

    def __init__(self, client: TestClient) -> None:
        body = client.post("/auth/device").json()
        self.user_id: int = body["user_id"]
        self.headers = {"Authorization": f"Bearer {body['token']}"}
        self.client = client

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        return self.client.request(method, path, headers=self.headers, **kwargs)

    def create_agent(self, config: dict[str, Any] | None = None) -> int:
        response = self.call("POST", "/agents", json={"config": config or reminder_config()})
        assert response.status_code == 201, response.text
        agent_id: int = response.json()["id"]
        return agent_id

    def run_agent(self, agent_id: int) -> dict[str, Any]:
        response = self.call("POST", f"/agents/{agent_id}/run", json={"input": {}})
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        assert body["status"] == "succeeded", body
        return body

    def plan(self) -> list[dict[str, Any]]:
        response = self.call("GET", "/notifications/plan")
        assert response.status_code == 200, response.text
        items: list[dict[str, Any]] = response.json()["items"]
        return items

    def records(self, collection_id: int) -> list[dict[str, Any]]:
        response = self.call("GET", f"/collections/{collection_id}/records")
        assert response.status_code == 200, response.text
        body = response.json()
        items: list[dict[str, Any]] = body["items"] if isinstance(body, dict) else body
        return items

    def collection_id(self, key: str = "meds") -> int:
        response = self.call("GET", "/collections")
        collection_id: int = next(c["id"] for c in response.json() if c["key"] == key)
        return collection_id
