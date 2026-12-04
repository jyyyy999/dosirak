"""GET /agents/{id}/sentence: 빈칸 경로가 실제 설정 위치를 가리키고, 고친 값이 저장까지 이어진다."""

import copy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.blocks import load_blocks
from app.engine.block import BLOCK_REGISTRY
from tests.editor.helpers import create_agent, new_user_headers

load_blocks()
TEMPLATES = sorted(p.stem for p in (Path(__file__).parents[2] / "app" / "templates").glob("*.json"))
_MISSING = object()


def read(root: Any, path: list[Any]) -> Any:
    for key in path:
        try:
            root = root[key]
        except (KeyError, IndexError, TypeError):
            return _MISSING
    return root


def replace_at(root: Any, path: list[Any], value: Any) -> Any:
    """모바일 sentence.ts replaceAt과 같은 동작: 경로의 객체에 키를 쓴다(없으면 객체를 만든다)."""
    result = copy.deepcopy(root)
    target = result
    for key in path[:-1]:
        if isinstance(target, dict) and target.get(key) is None:
            target[key] = {}
        target = target[key]
    target[path[-1]] = value
    return result


def slots(sentence: dict[str, Any]) -> list[dict[str, Any]]:
    return [p for p in sentence["parts"] if "slot" in p]


def find(sentence: dict[str, Any], *tail: Any) -> dict[str, Any]:
    return next(p for p in slots(sentence) if p["path"][-len(tail) :] == list(tail))


def agent_state(client: TestClient, headers: dict[str, str], agent_id: int) -> dict[str, Any]:
    response = client.get(f"/agents/{agent_id}", headers=headers)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def sentence_of(client: TestClient, headers: dict[str, str], agent_id: int) -> dict[str, Any]:
    response = client.get(f"/agents/{agent_id}/sentence", headers=headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize("template", TEMPLATES)
def test_every_slot_path_points_to_config(
    client: TestClient, auth_headers: dict[str, str], template: str
) -> None:
    agent = create_agent(client, auth_headers, template)
    config = agent_state(client, auth_headers, agent["id"])["config"]
    sentence = sentence_of(client, auth_headers, agent["id"])
    assert sentence["parts"], template
    for part in sentence["parts"]:
        assert set(part) in ({"text"}, {"slot", "path", "value"}, {"slot", "path"}), part
    for part in slots(sentence):
        slot, path = part["slot"], part["path"]
        assert slot["title"] and "_" not in slot["title"], slot
        assert "cron" not in path
        owner = read(config, path[:-1])
        if isinstance(owner, dict) and path[-1] in ("times", "weekdays") and "cron" in owner:
            continue  # cron을 나눈 가상 빈칸
        found = read(config, path)
        if slot["kind"] == "weekdays" and found in (None, _MISSING):
            assert part["value"] == []  # 요일을 정하지 않으면 매일
        elif found is _MISSING:
            # 설정에 없으면 재료 기본값을 보여준다.
            section, index, _, *rest = path
            step = config[section][index]
            schema = BLOCK_REGISTRY[step["block"]].config_schema
            defaults = schema.model_validate(step["config"]).model_dump(mode="json")
            assert part.get("value") == read(defaults, rest), path
        else:
            assert part.get("value", None) == found, path


def test_round_trip_saves_edited_slots(client: TestClient, auth_headers: dict[str, str]) -> None:
    agent = create_agent(client, auth_headers, "class_alarm")
    config = agent_state(client, auth_headers, agent["id"])["config"]
    sentence = sentence_of(client, auth_headers, agent["id"])

    briefing = find(sentence, "briefing_time")
    assert briefing["slot"] == {"kind": "time", "title": "아침 브리핑 시각"}
    assert briefing["value"] == "08:00"
    notify = find(sentence, "notify_before_min")
    assert notify == {
        "slot": {
            "kind": "duration",
            "title": "수업 알림 시점",
            "description": "수업 시작 몇 분 전에 알릴지",
            "unit": "분",
            "minimum": 0,
            "maximum": 180,
            "step": 1,
        },
        "path": ["steps", 0, "config", "notify_before_min"],
    }
    hours = find(sentence, "assignment_remind_before_hours")
    assert hours["value"] == [24, 1]
    assert hours["slot"]["unit"] == "시간" and hours["slot"]["multiple"] is True
    days = find(sentence, "days_ahead")
    assert days["slot"]["unit"] == "일" and days["slot"]["minimum"] == 1
    enabled = find(sentence, "briefing_enabled")
    assert enabled["slot"]["options"] == [
        {"value": True, "label": "보내요"},
        {"value": False, "label": "보내지 않아요"},
    ]
    times, weekdays = (
        find(sentence, "triggers", 2, "times"),
        find(sentence, "triggers", 2, "weekdays"),
    )
    assert times["value"] == ["00:05"] and times["slot"]["kind"] == "times"
    assert weekdays["value"] == [] and weekdays["slot"]["kind"] == "weekdays"

    edited = replace_at(config, briefing["path"], "07:30")
    edited = replace_at(edited, hours["path"], [48, 2])
    edited = replace_at(edited, times["path"], ["06:00"])
    edited = replace_at(edited, weekdays["path"], ["mon", "tue", "wed", "thu", "fri"])
    check = client.post(
        f"/agents/{agent['id']}/config/validate", json={"config": edited}, headers=auth_headers
    )
    assert check.status_code == 200 and check.json()["ok"] is True, check.text
    saved = client.put(
        f"/agents/{agent['id']}/config",
        json={"config": edited, "base_version": agent["current_version"]},
        headers=auth_headers,
    )
    assert saved.status_code == 200, saved.text

    stored = agent_state(client, auth_headers, agent["id"])["config"]
    assert read(stored, briefing["path"]) == "07:30"
    assert read(stored, hours["path"]) == [48, 2]
    assert stored["triggers"][2] == {
        "type": "schedule",
        "cron": "0 6 * * mon-fri",
        "timezone": "Asia/Seoul",
    }
    again = sentence_of(client, auth_headers, agent["id"])
    assert find(again, "briefing_time")["value"] == "07:30"
    assert find(again, "triggers", 2, "times")["value"] == ["06:00"]
    assert find(again, "triggers", 2, "weekdays")["value"] == ["mon", "tue", "wed", "thu", "fri"]


def test_bad_virtual_value_is_reported_on_its_slot(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    agent = create_agent(client, auth_headers, "class_alarm")
    config = agent_state(client, auth_headers, agent["id"])["config"]
    edited = replace_at(config, ["triggers", 2, "times"], [])
    check = client.post(
        f"/agents/{agent['id']}/config/validate", json={"config": edited}, headers=auth_headers
    )
    assert check.json() == {
        "ok": False,
        "errors": [
            {
                "step_index": None,
                "path": "triggers[2].times",
                "message": "시각을 하나 이상 골라 주세요.",
            }
        ],
        "diff_summary": [],
    }
    saved = client.put(
        f"/agents/{agent['id']}/config",
        json={"config": edited, "base_version": agent["current_version"]},
        headers=auth_headers,
    )
    assert saved.status_code == 422


def test_sentence_text_reads_naturally(client: TestClient, auth_headers: dict[str, str]) -> None:
    agent = create_agent(client, auth_headers, "class_alarm")
    sentence = sentence_of(client, auth_headers, agent["id"])
    texts = [p["text"] for p in sentence["parts"] if "text" in p]
    assert texts[0] == "수업이 바뀔 때, 과제가 바뀔 때, "
    assert " 동안 수업 시작 " in texts
    assert "에 오늘 브리핑을 " in texts


def test_input_pipeline_is_one_sentence(client: TestClient, auth_headers: dict[str, str]) -> None:
    water = {
        "key": "water",
        "name": "물 마시기",
        "fields": [{"key": "cups", "label": "잔 수", "type": "integer"}],
    }
    config = {
        "name": "물 기록",
        "triggers": [{"type": "manual_input", "accepts": ["text"]}],
        "steps": [
            {"block": "text_input", "config": {}},
            {"block": "llm_extract", "config": {"collection": "water"}},
            {"block": "save_records", "config": {}},
        ],
        "collections": [water],
    }
    response = client.post("/agents", json={"config": config}, headers=auth_headers)
    assert response.status_code == 201, response.text
    sentence = sentence_of(client, auth_headers, response.json()["id"])
    assert sentence["parts"] == [
        {"text": "직접 입력할 때 말로 "},
        {
            "slot": {
                "kind": "collection",
                "title": "기록할 냉장고",
                "options": [{"value": "water", "label": "물 마시기"}],
            },
            "path": ["steps", 1, "config", "collection"],
            "value": "water",
        },
        {"text": "에 기록하기."},
    ]


def test_sentence_is_scoped_to_owner(client: TestClient, auth_headers: dict[str, str]) -> None:
    agent = create_agent(client, auth_headers, "class_alarm")
    other = new_user_headers(client)
    assert client.get(f"/agents/{agent['id']}/sentence", headers=other).status_code == 404
    assert client.get("/agents/99999/sentence", headers=auth_headers).status_code == 404
    assert client.get(f"/agents/{agent['id']}/sentence").status_code == 401
