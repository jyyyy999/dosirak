"""POST /agents/{id}/preview, POST /agents/{id}/test-fire (시각 고정)."""

import copy
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.engine import push
from app.models import AgentVersion, NotificationPlan
from app.routers import friendly
from app.schemas.data import PushItem
from tests.editor.helpers import create_agent, new_user_headers

# 2026-12-07(월) 10:00 서울
NOW = datetime(2026, 12, 7, 1, 0, tzinfo=UTC)
MEDS = {
    "key": "meds",
    "name": "영양제",
    "fields": [
        {"key": "name", "label": "이름", "type": "text", "required": True},
        {"key": "at", "label": "시각", "type": "datetime"},
        {"key": "done", "label": "먹음", "type": "bool"},
    ],
}
MEDS_AGENT = {
    "name": "영양제 알림",
    "triggers": [{"type": "manual_input", "accepts": ["text"]}],
    "steps": [
        {
            "block": "record_reminder",
            "config": {
                "collection": "meds",
                "when_field": "at",
                "until_field": "done",
                "title_template": "{name} 먹을 시간이에요",
                "escalation": [60],
            },
        }
    ],
    "collections": [MEDS],
}


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(friendly, "now_utc", lambda: NOW)
    friendly.test_fires.clear()
    yield
    friendly.test_fires.clear()


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str | None, list[PushItem]]]:
    calls: list[tuple[str | None, list[PushItem]]] = []

    async def fake_send(token: str | None, items: list[PushItem]) -> dict[str, int]:
        calls.append((token, list(items)))
        return {"accepted": len(items), "failed": 0, "skipped": 0}

    monkeypatch.setattr(push, "send_push", fake_send)
    return calls


def config_of(client: TestClient, headers: dict[str, str], agent_id: int) -> dict[str, Any]:
    response = client.get(f"/agents/{agent_id}", headers=headers)
    assert response.status_code == 200
    config: dict[str, Any] = response.json()["config"]
    return config


def preview(
    client: TestClient, headers: dict[str, str], agent_id: int, config: dict[str, Any]
) -> Any:
    return client.post(f"/agents/{agent_id}/preview", json={"config": config}, headers=headers)


def meds_agent(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = client.post("/agents", json={"config": MEDS_AGENT}, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def test_preview_lists_next_week_in_order_without_saving(
    client: TestClient, auth_headers: dict[str, str], session_factory: sessionmaker[Session]
) -> None:
    agent = create_agent(client, auth_headers, "supplement")
    config = config_of(client, auth_headers, agent["id"])
    with session_factory() as db:
        plans = db.scalar(select(func.count()).select_from(NotificationPlan))
        versions = db.scalar(select(func.count()).select_from(AgentVersion))

    draft = copy.deepcopy(config)
    draft["steps"][0]["config"]["schedules"][0]["time"] = "07:00"
    response = preview(client, auth_headers, agent["id"], draft)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "assumed_record": False,
        "events": [
            {"text": "내일 07:00 · 아침 영양제"},
            {"text": "모레 07:00 · 아침 영양제"},
            {"text": "12월 10일(목) 07:00 · 아침 영양제"},
            {"text": "12월 11일(금) 07:00 · 아침 영양제"},
            {"text": "12월 12일(토) 07:00 · 아침 영양제"},
            {"text": "12월 13일(일) 07:00 · 아침 영양제"},
            {"text": "12월 13일(일) 21:00 · 주간 복용 현황"},
            {"text": "12월 14일(월) 07:00 · 아침 영양제"},
        ],
    }
    # 초안은 저장되지 않고 알림 계획도 바뀌지 않는다.
    assert config_of(client, auth_headers, agent["id"]) == config
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(NotificationPlan)) == plans
        assert db.scalar(select(func.count()).select_from(AgentVersion)) == versions


def test_preview_uses_sentence_times(client: TestClient, auth_headers: dict[str, str]) -> None:
    agent = create_agent(client, auth_headers, "supplement")
    draft = config_of(client, auth_headers, agent["id"])
    draft["outputs"][0]["trigger"]["times"] = ["09:00"]
    draft["outputs"][0]["trigger"]["weekdays"] = ["tue"]
    texts = [e["text"] for e in preview(client, auth_headers, agent["id"], draft).json()["events"]]
    assert "내일 09:00 · 주간 복용 현황" in texts
    assert not any("21:00" in t for t in texts)


def test_preview_assumes_example_record_until_one_exists(
    client: TestClient, auth_headers: dict[str, str], session_factory: sessionmaker[Session]
) -> None:
    agent = meds_agent(client, auth_headers)
    config = config_of(client, auth_headers, agent["id"])
    first = preview(client, auth_headers, agent["id"], config).json()
    assert first["assumed_record"] is True
    assert first["events"][:3] == [
        {"text": "내일 08:00 · 예시 이름 먹을 시간이에요"},
        {"text": "내일 09:00 · 예시 이름 먹을 시간이에요"},
        {"text": "내일 10:00 · 예시 이름 먹을 시간이에요"},
    ]
    assert len(first["events"]) == 10
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(NotificationPlan)) == 0

    collection = next(
        c for c in client.get("/collections", headers=auth_headers).json() if c["key"] == "meds"
    )
    record = {"data": {"name": "비타민D", "at": "2026-12-08T21:00:00+09:00", "done": False}}
    created = client.post(
        f"/collections/{collection['id']}/records", json=record, headers=auth_headers
    )
    assert created.status_code == 201, created.text
    second = preview(client, auth_headers, agent["id"], config).json()
    assert second["assumed_record"] is False
    assert second["events"][0] == {"text": "내일 21:00 · 비타민D 먹을 시간이에요"}
    # 23:00~07:30 조용한 시간에는 미뤄져 다음 날 07:30에 다시 알린다.
    assert second["events"][:4] == [
        {"text": "내일 21:00 · 비타민D 먹을 시간이에요"},
        {"text": "내일 22:00 · 비타민D 먹을 시간이에요"},
        {"text": "모레 07:30 · 비타민D 먹을 시간이에요"},
        {"text": "모레 08:00 · 비타민D 먹을 시간이에요"},
    ]


def test_preview_schedule_plan_assumes_example_course(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    agent = create_agent(client, auth_headers, "class_alarm")
    draft = config_of(client, auth_headers, agent["id"])
    draft["steps"][0]["config"]["notify_before_min"] = 30
    body = preview(client, auth_headers, agent["id"], draft).json()
    assert body["assumed_record"] is True
    assert body["events"][:2] == [
        {"text": "내일 08:00 · 오늘의 브리핑 · 12월 8일(화)"},
        {"text": "내일 09:30 · 예시 과목 수업 30분 전"},
    ]


def test_preview_rejects_invalid_draft(client: TestClient, auth_headers: dict[str, str]) -> None:
    agent = create_agent(client, auth_headers, "class_alarm")
    config = config_of(client, auth_headers, agent["id"])
    bad = copy.deepcopy(config)
    bad["steps"][0]["config"]["briefing_time"] = "25:00"
    response = preview(client, auth_headers, agent["id"], bad)
    assert response.status_code == 422
    assert response.json() == {"detail": "설정값을 확인해 주세요."}
    empty = copy.deepcopy(config)
    empty["triggers"][2]["times"] = []
    response = preview(client, auth_headers, agent["id"], empty)
    assert response.status_code == 422
    assert response.json() == {"detail": "시각을 하나 이상 골라 주세요."}


def test_preview_is_scoped_to_owner(client: TestClient, auth_headers: dict[str, str]) -> None:
    agent = create_agent(client, auth_headers, "supplement")
    config = config_of(client, auth_headers, agent["id"])
    other = new_user_headers(client)
    assert preview(client, other, agent["id"], config).status_code == 404


def _register_token(client: TestClient, headers: dict[str, str], token: str) -> None:
    response = client.put("/auth/push-token", json={"expo_push_token": token}, headers=headers)
    assert response.status_code == 204


def test_test_fire_sends_first_event_with_prefix(
    client: TestClient,
    auth_headers: dict[str, str],
    sent: list[tuple[str | None, list[PushItem]]],
    session_factory: sessionmaker[Session],
) -> None:
    agent = create_agent(client, auth_headers, "supplement")
    draft = config_of(client, auth_headers, agent["id"])
    draft["steps"][0]["config"]["schedules"][0]["title"] = "저녁 영양제"
    path = f"/agents/{agent['id']}/test-fire"

    assert client.post(path, json={"config": draft}, headers=auth_headers).status_code == 409
    assert sent == []

    _register_token(client, auth_headers, "ExponentPushToken[me]")
    response = client.post(path, json={"config": draft}, headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"deferred_until": None}
    assert sent == [
        (
            "ExponentPushToken[me]",
            [PushItem(title="[미리보기] 저녁 영양제", body="챙겨 드셨나요?", deeplink=None)],
        )
    ]
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(NotificationPlan)) == 0


def test_test_fire_daily_limit_per_user(
    client: TestClient, auth_headers: dict[str, str], sent: list[tuple[str | None, list[PushItem]]]
) -> None:
    agent = create_agent(client, auth_headers, "supplement")
    config = config_of(client, auth_headers, agent["id"])
    _register_token(client, auth_headers, "ExponentPushToken[me]")
    path = f"/agents/{agent['id']}/test-fire"
    for _ in range(friendly.TEST_FIRE_DAILY_LIMIT):
        assert client.post(path, json={"config": config}, headers=auth_headers).status_code == 200
    over = client.post(path, json={"config": config}, headers=auth_headers)
    assert over.status_code == 429
    assert over.json() == {"detail": "시험 발송은 하루 20번까지 할 수 있어요. 내일 다시 해 주세요."}
    assert len(sent) == 20

    other = new_user_headers(client)
    _register_token(client, other, "ExponentPushToken[other]")
    # 남의 반찬은 보낼 수 없고, 다른 사용자의 횟수는 따로 센다.
    assert client.post(path, json={"config": config}, headers=other).status_code == 404
    mine = create_agent(client, other, "supplement")
    other_config = config_of(client, other, mine["id"])
    response = client.post(
        f"/agents/{mine['id']}/test-fire", json={"config": other_config}, headers=other
    )
    assert response.status_code == 200
    assert sent[-1][0] == "ExponentPushToken[other]"


def test_test_fire_without_events(client: TestClient, auth_headers: dict[str, str]) -> None:
    config = {
        "name": "메모",
        "triggers": [{"type": "manual_input", "accepts": ["text"]}],
        "steps": [{"block": "text_input", "config": {}}],
    }
    agent = client.post("/agents", json={"config": config}, headers=auth_headers).json()
    _register_token(client, auth_headers, "ExponentPushToken[me]")
    assert preview(client, auth_headers, agent["id"], config).json() == {
        "assumed_record": False,
        "events": [],
    }
    response = client.post(
        f"/agents/{agent['id']}/test-fire", json={"config": config}, headers=auth_headers
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "앞으로 7일 동안 보낼 알림이 없어요."}
