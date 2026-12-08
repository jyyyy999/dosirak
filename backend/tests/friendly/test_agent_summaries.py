"""GET /agents 목록의 summary(한 줄 문장)·condition_summary(조건 요약)."""

import copy
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlalchemy.orm import Session

from app.friendly.sentence import Sentence, plain_text
from app.models import Agent, AgentVersion
from app.records.spec import CollectionSpec
from tests.reminder.helpers import Device

WATER: dict[str, Any] = {
    "key": "water",
    "name": "물",
    "fields": [{"key": "cups", "label": "잔", "type": "integer"}],
}


def water_agent(name: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "name": name,
        "triggers": [{"type": "manual_input", "accepts": []}],
        "steps": steps,
        "outputs": [],
        "collections": [copy.deepcopy(WATER)],
    }


REMINDER = {
    "block": "recurring_reminder",
    "config": {"schedules": [{"time": "09:00", "title": "물 마시기"}], "days_ahead": 1},
}
CONDITION = {"block": "condition", "config": {"rules": [{"field": "cups", "op": ">", "value": 3}]}}
PERIOD = {
    "block": "active_period",
    "config": {"active_from": "2026-12-01", "active_until": "2027-02-28"},
}


def listed(device: Device) -> dict[str, dict[str, Any]]:
    response = device.call("GET", "/agents")
    assert response.status_code == 200, response.text
    return {item["name"]: item for item in response.json()}


def sentence_text(device: Device, agent_id: int) -> str:
    body = device.call("GET", f"/agents/{agent_id}/sentence").json()
    fridge = {
        c["key"]: CollectionSpec.model_validate(
            {k: c[k] for k in ("key", "name", "fields") if k in c}
        )
        for c in [copy.deepcopy(WATER)]
    }
    return plain_text(Sentence.model_validate(body).parts, fridge)


def test_list_gives_sentence_and_condition_summary(client: TestClient) -> None:
    me, other = Device(client), Device(client)
    plain = me.create_agent(water_agent("물 알림", [REMINDER]))
    guarded = me.create_agent(water_agent("많이 마신 날", [CONDITION, PERIOD, REMINDER]))
    other.create_agent(water_agent("남의 반찬", [REMINDER]))

    items = listed(me)
    assert set(items) == {"물 알림", "많이 마신 날"}  # 다른 사용자 반찬은 없다
    assert items["물 알림"]["summary"] == sentence_text(me, plain)
    assert "물 마시기" in items["물 알림"]["summary"]
    assert items["물 알림"]["condition_summary"] is None
    assert items["많이 마신 날"]["summary"] == sentence_text(me, guarded)
    assert items["많이 마신 날"]["condition_summary"] == (
        "잔 항목이 3 초과인 기록만 · 2026-12-01부터 2027-02-28까지 올해만"
    )
    # 기존 필드는 그대로 있다.
    assert {"id", "name", "enabled", "template_key", "created_at"} <= set(items["물 알림"])


def test_broken_config_gives_null_and_list_has_no_n_plus_one(
    client: TestClient, db: Session, engine: Engine
) -> None:
    me = Device(client)
    first = me.create_agent(water_agent("하나", [REMINDER]))
    broken = db.get(Agent, first)
    assert broken is not None
    db.add(AgentVersion(agent_id=first, version=99, config_json={"steps": "망가짐"}))
    db.flush()
    broken.current_version_id = db.query(AgentVersion).filter_by(version=99).one().id
    db.commit()

    statements: list[str] = []

    def count(*args: Any) -> None:
        statements.append(args[2])

    def queries_for_list() -> int:
        statements.clear()
        event.listen(engine, "before_cursor_execute", count)
        try:
            listed(me)
        finally:
            event.remove(engine, "before_cursor_execute", count)
        return len(statements)

    few = queries_for_list()
    for i in range(5):
        me.create_agent(water_agent(f"더 {i}", [CONDITION, REMINDER]))
    assert queries_for_list() == few

    items = listed(me)
    assert items["하나"]["summary"] is None
    assert items["하나"]["condition_summary"] is None
    assert items["더 0"]["condition_summary"] == "잔 항목이 3 초과인 기록만"
