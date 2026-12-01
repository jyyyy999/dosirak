"""기록 저장소 테스트 도우미: 예시 설정(운동 기록), API 호출."""

import copy
from typing import Any

from fastapi.testclient import TestClient

WORKOUT_COLLECTION: dict[str, Any] = {
    "key": "workout",
    "name": "운동 기록",
    "fields": [
        {"key": "exercise", "label": "종목", "type": "text", "required": True},
        {"key": "weight", "label": "무게", "type": "number", "unit": "kg"},
        {"key": "reps", "label": "횟수", "type": "integer", "unit": "회"},
        {"key": "minutes", "label": "운동 시간", "type": "duration_min"},
        {"key": "memo", "label": "메모", "type": "text"},
    ],
    "display": {
        "primary_field": "exercise",
        "summaries": [
            {"field": "minutes", "agg": "sum", "period": "week", "label": "이번 주 운동"},
            {"field": None, "agg": "count", "period": "day", "label": "오늘 기록"},
            {"field": "weight", "agg": "max", "period": "month", "label": "이번 달 최고 무게"},
        ],
    },
}


def workout_config(**overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "name": "운동 일지",
        "triggers": [{"type": "manual_input", "accepts": ["text"]}],
        "steps": [],
        "outputs": [],
        "collections": [copy.deepcopy(WORKOUT_COLLECTION)],
    }
    config.update(overrides)
    return config


def create_workout_agent(
    client: TestClient, headers: dict[str, str], config: dict[str, Any] | None = None
) -> dict[str, Any]:
    response = client.post("/agents", json={"config": config or workout_config()}, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def collections_of(
    client: TestClient, headers: dict[str, str], **params: Any
) -> list[dict[str, Any]]:
    response = client.get("/collections", params=params, headers=headers)
    assert response.status_code == 200, response.text
    body: list[dict[str, Any]] = response.json()
    return body


def only_collection(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    items = collections_of(client, headers)
    assert len(items) == 1, items
    return items[0]


def add_record(
    client: TestClient,
    headers: dict[str, str],
    collection_id: int,
    data: dict[str, Any],
    occurred_at: str | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"data": data}
    if occurred_at is not None:
        body["occurred_at"] = occurred_at
    response = client.post(f"/collections/{collection_id}/records", json=body, headers=headers)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def propose(client: TestClient, headers: dict[str, str], agent_id: int, message: str) -> Any:
    return client.post(
        f"/agents/{agent_id}/edit/propose", json={"message": message}, headers=headers
    )


def confirm(client: TestClient, headers: dict[str, str], agent_id: int, proposal_id: str) -> Any:
    return client.post(
        f"/agents/{agent_id}/edit/confirm", json={"proposal_id": proposal_id}, headers=headers
    )
