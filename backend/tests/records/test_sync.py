"""동기화: 에이전트 생성·버전 확정·롤백 → Collection. 필드 숨김, 타입 변경 거부, diff 요약."""

import copy
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.editor.proposals import ProposalStore
from app.editor.summary import summarize_config_diff
from app.models import Agent, AgentVersion, Collection
from app.templates import load_template
from tests.editor.helpers import FakeLLM, llm_response, op
from tests.records.helpers import (
    WORKOUT_COLLECTION,
    add_record,
    collections_of,
    confirm,
    create_workout_agent,
    only_collection,
    propose,
    workout_config,
)

RPE = {"key": "rpe", "label": "RPE", "type": "number"}
MEMO_INDEX = 4


def _fields(collection: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {field["key"]: field for field in collection["spec"]["fields"]}


def _apply(
    client: TestClient,
    headers: dict[str, str],
    fake_llm: FakeLLM,
    agent_id: int,
    *ops: Any,
) -> dict[str, Any]:
    fake_llm.queue(llm_response(*ops))
    proposal = propose(client, headers, agent_id, "변경")
    assert proposal.status_code == 200, proposal.text
    body: dict[str, Any] = proposal.json()
    confirmed = confirm(client, headers, agent_id, body["proposal_id"])
    assert confirmed.status_code == 200, confirmed.text
    return body


# --- 생성 ---------------------------------------------------------------------


def test_create_agent_syncs_collections(client: TestClient, auth_headers: dict[str, str]) -> None:
    agent = create_workout_agent(client, auth_headers)
    assert agent["config"]["collections"][0]["key"] == "workout"
    collection = only_collection(client, auth_headers)
    assert collection["agent_id"] == agent["id"]
    assert collection["name"] == "운동 기록"
    assert collection["archived"] is False
    assert list(_fields(collection)) == ["exercise", "weight", "reps", "minutes", "memo"]
    assert collections_of(client, auth_headers, agent_id=agent["id"]) == [collection]
    assert collections_of(client, auth_headers, agent_id=agent["id"] + 100) == []


def test_template_agent_without_collections_creates_none(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post("/agents", json={"template_key": "ledger"}, headers=auth_headers)
    assert response.status_code == 201, response.text
    assert response.json()["config"]["collections"] == []
    assert collections_of(client, auth_headers, include_archived=True) == []


def test_create_agent_rejects_invalid_collection_in_korean(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    bad = copy.deepcopy(WORKOUT_COLLECTION)
    bad["fields"].append({"key": "price", "label": "가격", "type": "number", "unit": "원"})
    response = client.post(
        "/agents", json={"config": workout_config(collections=[bad])}, headers=auth_headers
    )
    assert response.status_code == 422
    assert "integer 타입만" in response.text


# --- 버전 확정 ----------------------------------------------------------------


def test_add_field_shows_korean_diff_and_syncs(
    client: TestClient, auth_headers: dict[str, str], fake_llm: FakeLLM, store: ProposalStore
) -> None:
    agent = create_workout_agent(client, auth_headers)
    proposal = _apply(
        client, auth_headers, fake_llm, agent["id"], op("add", "/collections/0/fields/-", RPE)
    )
    assert proposal["diff_summary"] == ["운동 기록: 필드 'RPE(숫자)' 추가"]
    assert "rpe" in _fields(only_collection(client, auth_headers))


def test_removed_field_is_hidden_and_data_kept(
    client: TestClient, auth_headers: dict[str, str], fake_llm: FakeLLM, store: ProposalStore
) -> None:
    agent = create_workout_agent(client, auth_headers)
    collection = only_collection(client, auth_headers)
    record = add_record(
        client, auth_headers, collection["id"], {"exercise": "스쿼트", "memo": "무릎 조심"}
    )

    proposal = _apply(
        client,
        auth_headers,
        fake_llm,
        agent["id"],
        op("remove", f"/collections/0/fields/{MEMO_INDEX}"),
    )
    assert proposal["diff_summary"] == ["운동 기록: 필드 '메모' 숨김"]

    collection = only_collection(client, auth_headers)
    memo = _fields(collection)["memo"]
    assert memo["hidden"] is True
    assert memo["type"] == "text"
    # 기존 기록의 값은 그대로 남는다.
    response = client.get(
        f"/collections/{collection['id']}/records/{record['id']}", headers=auth_headers
    )
    assert response.json()["data"] == {"exercise": "스쿼트", "memo": "무릎 조심"}
    # 숨긴 필드에 새 값은 못 쓴다.
    response = client.post(
        f"/collections/{collection['id']}/records",
        json={"data": {"exercise": "런지", "memo": "x"}},
        headers=auth_headers,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["errors"]["memo"] == "숨긴 필드라 새 값을 쓸 수 없습니다."
    # 다른 필드를 고쳐도 숨긴 필드 값은 유지된다.
    response = client.patch(
        f"/collections/{collection['id']}/records/{record['id']}",
        json={"data": {"reps": 10}},
        headers=auth_headers,
    )
    assert response.json()["data"] == {"exercise": "스쿼트", "memo": "무릎 조심", "reps": 10}


def test_hidden_flag_diff_and_unhide(
    client: TestClient, auth_headers: dict[str, str], fake_llm: FakeLLM, store: ProposalStore
) -> None:
    agent = create_workout_agent(client, auth_headers)
    path = f"/collections/0/fields/{MEMO_INDEX}/hidden"
    hidden = _apply(client, auth_headers, fake_llm, agent["id"], op("add", path, True))
    assert hidden["diff_summary"] == ["운동 기록: 필드 '메모' 숨김"]
    shown = _apply(client, auth_headers, fake_llm, agent["id"], op("replace", path, False))
    assert shown["diff_summary"] == ["운동 기록: 필드 '메모' 다시 표시"]
    assert _fields(only_collection(client, auth_headers))["memo"]["hidden"] is False


def test_incompatible_type_change_rejected_and_reason_sent_to_llm(
    client: TestClient, auth_headers: dict[str, str], fake_llm: FakeLLM, store: ProposalStore
) -> None:
    agent = create_workout_agent(client, auth_headers)
    bad = llm_response(op("replace", f"/collections/0/fields/{MEMO_INDEX}/type", "number"))
    fake_llm.queue(bad, bad)
    response = propose(client, auth_headers, agent["id"], "메모를 숫자로")
    assert response.status_code == 422
    (error,) = response.json()["detail"]["errors"]
    assert "텍스트에서 숫자(으)로 바꿀 수 없습니다" in error
    # 재요청 메시지에 같은 한국어 이유가 들어간다.
    retry_prompt = fake_llm.calls[1]["messages"][-1]["content"]
    assert "텍스트에서 숫자(으)로 바꿀 수 없습니다" in retry_prompt
    assert len(store) == 0


def test_retry_with_new_field_succeeds(
    client: TestClient, auth_headers: dict[str, str], fake_llm: FakeLLM, store: ProposalStore
) -> None:
    agent = create_workout_agent(client, auth_headers)
    fake_llm.queue(
        llm_response(op("replace", f"/collections/0/fields/{MEMO_INDEX}/type", "number")),
        llm_response(
            op(
                "add",
                "/collections/0/fields/-",
                {"key": "memo_score", "label": "메모 점수", "type": "number"},
            )
        ),
    )
    response = propose(client, auth_headers, agent["id"], "메모를 숫자로")
    assert response.status_code == 200, response.text
    assert response.json()["diff_summary"] == ["운동 기록: 필드 '메모 점수(숫자)' 추가"]


def test_readding_hidden_field_with_other_type_is_rejected(
    client: TestClient, auth_headers: dict[str, str], fake_llm: FakeLLM, store: ProposalStore
) -> None:
    agent = create_workout_agent(client, auth_headers)
    _apply(
        client,
        auth_headers,
        fake_llm,
        agent["id"],
        op("remove", f"/collections/0/fields/{MEMO_INDEX}"),
    )
    readd = llm_response(
        op("add", "/collections/0/fields/-", {"key": "memo", "label": "메모", "type": "integer"})
    )
    fake_llm.queue(readd, readd)
    response = propose(client, auth_headers, agent["id"], "메모 다시")
    assert response.status_code == 422
    assert "(숨긴 필드)" in response.json()["detail"]["errors"][0]


def test_compatible_type_change_allowed(
    client: TestClient, auth_headers: dict[str, str], fake_llm: FakeLLM, store: ProposalStore
) -> None:
    agent = create_workout_agent(client, auth_headers)
    proposal = _apply(
        client,
        auth_headers,
        fake_llm,
        agent["id"],
        op("replace", "/collections/0/fields/2/type", "number"),
    )
    assert proposal["diff_summary"] == ["운동 기록: 필드 '횟수' 타입 정수 → 숫자"]
    assert _fields(only_collection(client, auth_headers))["reps"]["type"] == "number"


def test_removed_collection_archived_then_restored_by_rollback(
    client: TestClient, auth_headers: dict[str, str], fake_llm: FakeLLM, store: ProposalStore
) -> None:
    agent = create_workout_agent(client, auth_headers)
    collection = only_collection(client, auth_headers)
    add_record(client, auth_headers, collection["id"], {"exercise": "데드리프트"})

    proposal = _apply(client, auth_headers, fake_llm, agent["id"], op("remove", "/collections/0"))
    assert proposal["diff_summary"] == ["기록 보관: 운동 기록 (저장된 기록은 유지)"]
    assert collections_of(client, auth_headers) == []
    (archived,) = collections_of(client, auth_headers, include_archived=True)
    assert archived["archived"] is True
    response = client.post(
        f"/collections/{archived['id']}/records",
        json={"data": {"exercise": "x"}},
        headers=auth_headers,
    )
    assert response.status_code == 409
    records = client.get(f"/collections/{archived['id']}/records", headers=auth_headers)
    assert records.json()["total"] == 1

    rollback = client.post(
        f"/agents/{agent['id']}/rollback", json={"version": 1}, headers=auth_headers
    )
    assert rollback.status_code == 200, rollback.text
    assert "기록 추가: 운동 기록" in rollback.json()["change_summary"]
    restored = only_collection(client, auth_headers)
    assert restored["id"] == collection["id"]
    assert restored["archived"] is False


def test_rollback_rejected_when_types_incompatible(
    client: TestClient, auth_headers: dict[str, str], fake_llm: FakeLLM, store: ProposalStore
) -> None:
    agent = create_workout_agent(client, auth_headers)
    _apply(
        client,
        auth_headers,
        fake_llm,
        agent["id"],
        op("replace", "/collections/0/fields/2/type", "number"),
    )
    response = client.post(
        f"/agents/{agent['id']}/rollback", json={"version": 1}, headers=auth_headers
    )
    assert response.status_code == 422
    assert "숫자에서 정수(으)로 바꿀 수 없습니다" in response.json()["detail"]["errors"][0]


def test_rollback_to_pre_collections_version(
    client: TestClient, auth_headers: dict[str, str], db: Session
) -> None:
    """collections 키가 없던 시절 저장된 버전도 그대로 읽고 되돌릴 수 있다."""
    response = client.post("/agents", json={"template_key": "class_alarm"}, headers=auth_headers)
    agent_id = response.json()["id"]
    version = db.scalar(select(AgentVersion).where(AgentVersion.agent_id == agent_id))
    assert version is not None
    legacy = load_template("class_alarm")
    assert "collections" not in legacy
    version.config_json = legacy
    db.commit()

    assert client.get(f"/agents/{agent_id}", headers=auth_headers).status_code == 200
    db.add(
        AgentVersion(
            agent_id=agent_id,
            version=2,
            config_json={**legacy, "name": "바뀐 이름"},
        )
    )
    db.commit()
    new_version = db.scalar(
        select(AgentVersion).where(AgentVersion.agent_id == agent_id, AgentVersion.version == 2)
    )
    assert new_version is not None
    agent = db.get(Agent, agent_id)
    assert agent is not None
    agent.current_version_id = new_version.id
    db.commit()

    response = client.post(
        f"/agents/{agent_id}/rollback", json={"version": 1}, headers=auth_headers
    )
    assert response.status_code == 200, response.text
    assert db.scalars(select(Collection)).all() == []


# --- diff 요약(순수) -----------------------------------------------------------


def test_collection_diff_summary_lines() -> None:
    old = workout_config()
    new = copy.deepcopy(old)
    collection = new["collections"][0]
    collection["name"] = "헬스 기록"
    collection["fields"][0]["label"] = "운동 종목"
    collection["fields"][1]["unit"] = "lb"
    collection["fields"][3]["required"] = True
    collection["fields"].append(
        {"key": "mood", "label": "기분", "type": "select", "options": ["좋음", "나쁨"]}
    )
    collection["display"]["primary_field"] = "mood"
    collection["display"]["summaries"] = [
        collection["display"]["summaries"][0],
        {"field": "reps", "agg": "avg", "period": "week", "label": "평균 횟수"},
    ]
    new["collections"].append(
        {
            "key": "sleep",
            "name": "수면",
            "fields": [{"key": "hours", "label": "수면 시간", "type": "number", "unit": "시간"}],
        }
    )
    assert summarize_config_diff(old, new) == [
        "기록 이름: 운동 기록 → 헬스 기록",
        "헬스 기록: 필드 이름 '종목' → '운동 종목'",
        "헬스 기록: 필드 '무게' 단위 kg → lb",
        "헬스 기록: 필드 '운동 시간' 필수로 변경",
        "헬스 기록: 필드 '기분(선택)' 추가",
        "헬스 기록: 대표 필드 종목 → 기분",
        "헬스 기록: 요약 삭제 '오늘 기록(기록 일간 개수)'",
        "헬스 기록: 요약 삭제 '이번 달 최고 무게(무게 월간 최대)'",
        "헬스 기록: 요약 추가 '평균 횟수(횟수 주간 평균)'",
        "기록 추가: 수면 (필드: 수면 시간(숫자, 시간))",
    ]
