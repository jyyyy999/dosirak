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


def save(
    client: TestClient, headers: dict[str, str], agent: dict[str, Any], config: dict[str, Any]
) -> None:
    check = client.post(
        f"/agents/{agent['id']}/config/validate", json={"config": config}, headers=headers
    )
    assert check.status_code == 200 and check.json()["ok"] is True, check.text
    saved = client.put(
        f"/agents/{agent['id']}/config",
        json={"config": config, "base_version": agent["current_version"]},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text


def test_round_trip_saves_edited_slots(client: TestClient, auth_headers: dict[str, str]) -> None:
    agent = create_agent(client, auth_headers, "class_alarm")
    config = agent_state(client, auth_headers, agent["id"])["config"]
    sentence = sentence_of(client, auth_headers, agent["id"])

    briefing = find(sentence, "briefing_time")
    assert briefing["slot"] == {"kind": "time", "title": "아침 브리핑 시각"}
    assert briefing["value"] == "08:00"
    hours = find(sentence, "assignment_remind_before_hours")
    assert hours["value"] == [24, 1]
    assert hours["slot"]["unit"] == "시간" and hours["slot"]["multiple"] is True
    enabled = find(sentence, "briefing_enabled")
    assert enabled["slot"]["options"] == [
        {"value": True, "label": "보내요"},
        {"value": False, "label": "보내지 않아요"},
    ]
    # 과목마다 정하는 수업 알림 시점·내부 계획 기간·내부 트리거는 빈칸이 없다.
    paths = [p["path"] for p in slots(sentence)]
    assert not [p for p in paths if p[-1] in ("notify_before_min", "days_ahead")]
    assert not [p for p in paths if p[0] == "triggers"]

    edited = replace_at(config, briefing["path"], "07:30")
    edited = replace_at(edited, hours["path"], [48, 2])
    save(client, auth_headers, agent, edited)

    stored = agent_state(client, auth_headers, agent["id"])["config"]
    assert read(stored, briefing["path"]) == "07:30"
    assert read(stored, hours["path"]) == [48, 2]
    assert stored["triggers"][2] == {
        "type": "schedule",
        "cron": "5 0 * * *",
        "timezone": "Asia/Seoul",
        "internal": True,
    }
    again = sentence_of(client, auth_headers, agent["id"])
    assert find(again, "briefing_time")["value"] == "07:30"


def test_user_trigger_is_shown_with_its_own_index(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    """내부 트리거 뒤에 사용자가 정한 시각 트리거를 붙이면 그것만 보이고, 경로는 원래 순서다."""
    agent = create_agent(client, auth_headers, "class_alarm")
    config = agent_state(client, auth_headers, agent["id"])["config"]
    config["triggers"].append({"type": "schedule", "cron": "0 7 * * mon", "timezone": "Asia/Seoul"})
    save(client, auth_headers, agent, config)
    agent = agent_state(client, auth_headers, agent["id"])

    sentence = sentence_of(client, auth_headers, agent["id"])
    trigger_paths = [p["path"] for p in slots(sentence) if p["path"][0] == "triggers"]
    assert trigger_paths == [["triggers", 3, "weekdays"], ["triggers", 3, "times"]]
    times, weekdays = (
        find(sentence, "triggers", 3, "times"),
        find(sentence, "triggers", 3, "weekdays"),
    )
    assert times["value"] == ["07:00"] and weekdays["value"] == ["mon"]
    assert sentence["parts"][0]["path"] == weekdays["path"]  # 맨 앞에 내부 트리거 글이 없다

    edited = replace_at(agent["config"], times["path"], ["06:00"])
    edited = replace_at(edited, weekdays["path"], ["mon", "tue", "wed", "thu", "fri"])
    save(client, auth_headers, agent, edited)
    stored = agent_state(client, auth_headers, agent["id"])["config"]
    # 사용자 트리거는 internal 기본값(False)을 저장하지 않아 예전 설정과 같은 JSON이다.
    assert stored["triggers"][3] == {
        "type": "schedule",
        "cron": "0 6 * * mon-fri",
        "timezone": "Asia/Seoul",
    }
    assert stored["triggers"][2]["internal"] is True


def test_output_schedule_slots_round_trip(client: TestClient, auth_headers: dict[str, str]) -> None:
    agent = create_agent(client, auth_headers, "supplement")
    config = agent_state(client, auth_headers, agent["id"])["config"]
    sentence = sentence_of(client, auth_headers, agent["id"])
    times = find(sentence, "outputs", 0, "trigger", "times")
    weekdays = find(sentence, "outputs", 0, "trigger", "weekdays")
    title = find(sentence, "schedules", 0, "title")
    assert times["value"] == ["21:00"] and weekdays["value"] == ["sun"]
    assert title["value"] == "아침 영양제"

    edited = replace_at(config, times["path"], ["20:30"])
    edited = replace_at(edited, title["path"], "저녁 약")
    save(client, auth_headers, agent, edited)
    stored = agent_state(client, auth_headers, agent["id"])["config"]
    assert stored["outputs"][0]["trigger"]["cron"] == "30 20 * * sun"
    again = sentence_of(client, auth_headers, agent["id"])
    texts = "".join(p.get("text", "") for p in again["parts"])
    assert "'을 알려줘요." in texts  # 바뀐 제목(저녁 약)에 맞춘 조사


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
    assert texts[0] == "수업 시작 전(과목마다 정한 시간)과 과제 마감 "
    assert "에 오늘 브리핑을 " in texts
    assert "(주말엔 " in texts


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
