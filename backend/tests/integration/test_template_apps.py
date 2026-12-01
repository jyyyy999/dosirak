"""템플릿으로 만든 앱(운동·회고·복용·과제 공지)을 HTTP로 끝까지 검증한다.

만들기 → 입력 실행(LLM은 공급자 계층에서 가짜) → 확인 대기 확정 → 기록·과제 저장 → 요약·알림 계획.
설정 편집기 요청("RPE 추가", "9시로")이 정상 diff로 나오는지도 본다.

실제 LLM·네트워크는 쓰지 않는다. 푸시는 발송 직전(runner.send_push)에서 가로챈다.
"""

import asyncio
import json
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.blocks.generic.save_records import SaveRecords
from app.blocks.schedule.save_assignments import SaveAssignmentsBlock
from app.engine import runner
from app.engine.block import SEOUL
from app.engine.runner import run_agent
from app.llm import service as llm_service
from app.llm.providers import ProviderRequest, ProviderResult
from app.models import RunTrigger
from app.routers.agent_edit import get_llm_fn
from app.schemas.data import PushItem
from app.templates import list_template_infos, list_template_keys
from tests.editor.helpers import FakeLLM, create_agent, llm_response, new_user_headers, op

NEW_TEMPLATES = ["workout", "reflection", "supplement", "assignment_notice"]


# --- 도우미 -----------------------------------------------------------------


@dataclass
class ScriptedProvider:
    """넣어 둔 응답을 순서대로 돌려주는 LLM 공급자. 요청은 requests에 남긴다."""

    name: str = "scripted"
    responses: list[Any] = field(default_factory=list)
    requests: list[ProviderRequest] = field(default_factory=list)

    def queue(self, *responses: Any) -> None:
        self.responses.extend(responses)

    async def complete(self, request: ProviderRequest) -> ProviderResult:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("예상하지 못한 LLM 호출")
        item = self.responses.pop(0)
        text = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        return ProviderResult(text, "claude-haiku-5-5", 10, 5)


def extracted(*rows: tuple[dict[str, Any], float]) -> dict[str, Any]:
    """llm_extract가 받는 구조화 응답. date_expression이 null이면 실행 시각으로 기록된다."""
    return {
        "records": [
            {"data": data, "date_expression": None, "confidence": confidence}
            for data, confidence in rows
        ]
    }


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> ScriptedProvider:
    scripted = ScriptedProvider()
    monkeypatch.setattr(llm_service, "get_provider", lambda _settings: scripted)
    return scripted


@pytest.fixture
def pushes(monkeypatch: pytest.MonkeyPatch) -> list[PushItem]:
    sent: list[PushItem] = []

    async def capture(token: str | None, items: Any) -> dict[str, int]:
        sent.extend(items)
        return {"accepted": 0, "failed": 0, "skipped": len(items)}

    monkeypatch.setattr(runner, "send_push", capture)
    return sent


@pytest.fixture
def pending(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[dict[str, Any]]]:
    """저장 블록이 확인 대기로 남긴 후보를 블록 출력에서 가로챈다.

    TODO(w1): 엔진 러너가 RunOut.output_summary에 records·saved_*_ids를 담으면(앱 pending.ts가
    기다리는 모양) 이 가로채기를 지우고 응답의 output_summary를 읽는다.
    """
    seen: dict[str, list[dict[str, Any]]] = {}
    for cls in (SaveRecords, SaveAssignmentsBlock):
        original = cls.run

        async def spy(self: Any, ctx: Any, data: Any, config: Any, _run: Any = original) -> Any:
            output = await _run(self, ctx, data, config)
            seen[self.name] = list(output.get("records", []))
            return output

        monkeypatch.setattr(cls, "run", spy)
    return seen


@pytest.fixture
def me(client: TestClient) -> Iterator[dict[str, str]]:
    headers = new_user_headers(client)
    client.headers.update(headers)
    yield headers


def run(client: TestClient, agent: dict[str, Any], **inputs: Any) -> dict[str, Any]:
    response = client.post(f"/agents/{agent['id']}/run", json={"input": inputs})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    assert result["status"] == "succeeded", result
    return result


def run_scheduled_output(agent: dict[str, Any], index: int = 0) -> None:
    """예약된 출력 블록이 그 시각에 단독 실행되는 것을 직접 흉내 낸다(스케줄러와 같은 호출)."""
    run_row = asyncio.run(run_agent(agent["id"], RunTrigger.SCHEDULE, {}, output_index=index))
    assert run_row.status == "succeeded", run_row.error


def collection_of(client: TestClient, agent: dict[str, Any], key: str) -> dict[str, Any]:
    rows = client.get("/collections", params={"agent_id": agent["id"]}).json()
    (found,) = [c for c in rows if c["key"] == key]
    return found  # type: ignore[no-any-return]


def confirm_records(
    client: TestClient, collection_id: int, candidates: list[dict[str, Any]]
) -> None:
    """앱 빠른 입력 미리보기의 '저장'과 같다: 후보를 기록 API로 저장한다."""
    for candidate in candidates:
        body = {"data": candidate["data"], "occurred_at": candidate["occurred_at"]}
        response = client.post(f"/collections/{collection_id}/records", json=body)
        assert response.status_code == 201, response.text


def seoul_clock(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(SEOUL).strftime("%H:%M")


def wait_for(check: Callable[[], bool], what: str, seconds: float = 5) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.05)
    pytest.fail(f"{what}이(가) {seconds}초 안에 일어나지 않았습니다.")


# --- 목록·메타데이터 -----------------------------------------------------------


def test_all_templates_are_listed_with_card_info(client: TestClient, me: dict[str, str]) -> None:
    listed = {t["key"]: t for t in client.get("/templates").json()}
    assert set(NEW_TEMPLATES) | {"ledger", "class_alarm"} <= listed.keys()
    assert {k: t["config"]["name"] for k, t in listed.items() if k in NEW_TEMPLATES} == {
        "workout": "운동 기록",
        "reflection": "하루 회고",
        "supplement": "복용 알림",
        "assignment_notice": "과제 공지 정리",
    }
    for key in NEW_TEMPLATES:
        assert client.get(f"/templates/{key}").json()["key"] == key
    # 카드에 쓸 이름·한 줄 설명·아이콘 키·카테고리가 모든 템플릿에 있다.
    infos = {i.key: i for i in list_template_infos()}
    assert set(infos) == set(list_template_keys()) == set(listed)
    for info in infos.values():
        assert info.name and info.description and info.icon and info.category_label


# --- 운동 기록 ------------------------------------------------------------------


def test_workout_extract_confirm_summary_and_digest(
    client: TestClient,
    me: dict[str, str],
    provider: ScriptedProvider,
    pending: dict[str, list[dict[str, Any]]],
    pushes: list[PushItem],
) -> None:
    agent = create_agent(client, me, "workout")
    workout = collection_of(client, agent, "workout")
    assert [f["key"] for f in workout["spec"]["fields"]] == [
        "date", "exercise", "weight", "sets", "reps", "memo",
    ]  # fmt: skip

    provider.queue(
        extracted(
            ({"exercise": "벤치프레스", "weight": 80, "sets": 5, "reps": 5}, 0.95),
            ({"exercise": "스쿼트", "weight": 100, "sets": 3, "reps": 5}, 0.9),
        )
    )
    result = run(client, agent, text="벤치 80 5x5,   스쿼트 100 3x5")
    assert result["status"] == "succeeded"
    # 추출 요청이 컬렉션 스키마로 만든 구조화 출력이었는지
    (request,) = provider.requests
    assert request.response_schema is not None and request.messages[1]["content"] == (
        "벤치 80 5x5, 스쿼트 100 3x5"  # text_input이 공백을 정리했다
    )
    # 기본값(confirm_before_save)이라 저장 전에 확인을 거친다.
    assert client.get(f"/collections/{workout['id']}/records").json()["total"] == 0
    candidates = pending["save_records"]
    assert [c["data"]["exercise"] for c in candidates] == ["벤치프레스", "스쿼트"]
    assert {c["pending_reason"] for c in candidates} == {"저장 전 확인이 필요합니다."}

    confirm_records(client, workout["id"], candidates)
    page = client.get(f"/collections/{workout['id']}/records").json()
    assert page["total"] == 2
    assert {r["data"]["exercise"]: r["data"]["weight"] for r in page["items"]} == {
        "벤치프레스": 80,
        "스쿼트": 100,
    }
    summary = client.get(f"/collections/{workout['id']}/summary", params={"period": "week"}).json()
    assert {i["label"]: i["value"] for i in summary["items"]} == {
        "이번 주 총 세트": 8,
        "이번 주 운동 기록": 2,
    }

    # 일요일 21시 예약 출력: 이번 주 요약이 컬렉션 화면으로 가는 푸시가 된다.
    run_scheduled_output(agent)
    (push,) = pushes
    assert push.title == "이번 주 운동 요약"
    assert push.body == "이번 주 총 세트 8세트 · 이번 주 운동 기록 2건"
    assert push.deeplink == f"dosirak://collections/{workout['id']}"


def test_workout_low_confidence_and_bad_rows_are_not_saved(
    client: TestClient,
    me: dict[str, str],
    provider: ScriptedProvider,
    pending: dict[str, list[dict[str, Any]]],
) -> None:
    agent = create_agent(client, me, "workout")
    workout = collection_of(client, agent, "workout")
    provider.queue(
        extracted(
            ({"exercise": "데드리프트", "weight": 120, "sets": 3, "reps": 3}, 0.4),
            ({"exercise": "풀업", "sets": 3, "reps": 8}, 0.9),  # 무게 없음 → 검증 실패
        )
    )
    run(client, agent, text="데드 120 3x3 풀업 3x8")
    (low,) = pending["save_records"]
    assert low["data"]["exercise"] == "데드리프트"
    assert low["pending_reason"] == "추출 신뢰도가 낮아 확인이 필요합니다."
    assert client.get(f"/collections/{workout['id']}/records").json()["total"] == 0


def test_text_input_is_not_run_without_text(
    client: TestClient, me: dict[str, str], provider: ScriptedProvider
) -> None:
    agent = create_agent(client, me, "workout")
    run(client, agent)  # 입력 없이 실행해도(예약 실행 등) LLM을 부르지 않고 성공한다.
    assert provider.requests == []


# --- 하루 회고 ------------------------------------------------------------------


def test_reflection_free_text_reminder_and_weekly_digest(
    client: TestClient,
    me: dict[str, str],
    provider: ScriptedProvider,
    pending: dict[str, list[dict[str, Any]]],
    pushes: list[PushItem],
) -> None:
    agent = create_agent(client, me, "reflection")
    reflection = collection_of(client, agent, "reflection")
    provider.queue(
        extracted(
            (
                {
                    "mood": "좋음",
                    "good": "운동을 빠짐없이 했다",
                    "improve": "야식을 먹었다",
                    "tomorrow": "일찍 자기",
                },
                0.92,
            )
        )
    )
    run(client, agent, text="오늘은 기분 좋았다. 운동은 했는데 야식이 아쉽다. 내일은 일찍 자자.")
    confirm_records(client, reflection["id"], pending["save_records"])
    (record,) = client.get(f"/collections/{reflection['id']}/records").json()["items"]
    assert record["data"] == {
        "mood": "좋음",
        "good": "운동을 빠짐없이 했다",
        "improve": "야식을 먹었다",
        "tomorrow": "일찍 자기",
    }

    # 같은 실행에서 매일 22:30 알림 계획이 만들어진다.
    items = client.get("/notifications/plan").json()["items"]
    assert len(items) >= 6
    assert {(i["kind"], i["title"], seoul_clock(i["fire_at"])) for i in items} == {
        ("reminder", "오늘 하루 어땠어?", "22:30")
    }
    assert {i["deeplink"] for i in items} == {"dosirak://collections"}

    run_scheduled_output(agent)
    (push,) = pushes
    assert push.title == "이번 주 회고"
    assert push.body == "이번 주 회고 1건"


# --- 복용 알림 ------------------------------------------------------------------


def test_supplement_reminder_button_records_intake_and_digest(
    client: TestClient, me: dict[str, str], pushes: list[PushItem]
) -> None:
    agent = create_agent(client, me, "supplement")
    intake = collection_of(client, agent, "intake")
    run(client, agent)  # 예약 실행(매일 00:05)과 같다: 앞으로 7일 알림 계획을 만든다.
    items = client.get("/notifications/plan").json()["items"]
    assert len(items) >= 6 and {seoul_clock(i["fire_at"]) for i in items} == {"08:00"}
    first = items[0]
    assert first["title"] == "아침 영양제"
    assert [a["label"] for a in first["actions"]] == ["먹었어요"]

    body = {"plan_id": first["plan_id"], "action_id": "taken"}
    recorded = client.post("/notifications/actions", json=body).json()
    assert recorded["status"] == "recorded"
    assert client.post("/notifications/actions", json=body).json()["status"] == "duplicate"
    page = client.get(f"/collections/{intake['id']}/records").json()
    assert page["total"] == 1
    assert page["items"][0]["data"] == {"name": "아침 영양제", "taken": True}
    assert page["items"][0]["source"] == "manual"

    run_scheduled_output(agent)
    (push,) = pushes
    assert (push.title, push.body) == ("주간 복용 현황", "이번 주 복용 1건")
    assert push.deeplink == f"dosirak://collections/{intake['id']}"


# --- 과제 공지 정리 ---------------------------------------------------------------


def due(days: int, hour: int = 23, minute: int = 59) -> str:
    day = datetime.now(SEOUL) + timedelta(days=days)
    return day.replace(hour=hour, minute=minute, second=0, microsecond=0).isoformat()


def assignment_kinds(client: TestClient) -> list[dict[str, Any]]:
    items = client.get("/notifications/plan", params={"to": _in_days(10)}).json()["items"]
    return [i for i in items if i["kind"] == "assignment"]


def _in_days(days: int) -> str:
    return (datetime.now(SEOUL) + timedelta(days=days)).isoformat()


def test_assignment_notice_pending_confirm_saves_and_refreshes_plan(
    client: TestClient,
    me: dict[str, str],
    provider: ScriptedProvider,
    pending: dict[str, list[dict[str, Any]]],
) -> None:
    alarm = create_agent(client, me, "class_alarm")
    notice = create_agent(client, me, "assignment_notice")
    course = client.post(
        "/courses",
        json={"name": "자료구조", "weekday": 1, "start_time": "10:00", "end_time": "11:00"},
    ).json()

    provider.queue(
        extracted(
            ({"course": "자료구조", "title": "연결 리스트 구현", "due_at": due(3)}, 0.95),
            ({"course": "물리학", "title": "중간 보고서", "due_at": due(5)}, 0.9),
        )
    )
    run(client, notice, text="[자료구조] 연결 리스트 구현 3일 뒤 자정까지\n[물리학] 중간 보고서")
    # 확인 전에는 아무것도 저장되지 않고 알림 계획도 그대로다.
    assert client.get("/assignments").json() == []
    assert assignment_kinds(client) == []
    first, second = pending["save_assignments"]
    assert first["assignment"]["course_id"] == course["id"]
    assert second["assignment"]["course_id"] is None
    assert second["assignment"]["title"] == "[물리학] 중간 보고서"  # 미분류는 과목명을 남긴다

    for candidate in (first, second):
        created = client.post("/assignments", json=candidate["assignment"])
        assert created.status_code == 201, created.text
    saved = {a["title"]: a["course_id"] for a in client.get("/assignments").json()}
    assert saved == {"연결 리스트 구현": course["id"], "[물리학] 중간 보고서": None}
    # 과제 API의 data_changed로 수업 알림 에이전트가 계획을 다시 만들었다.
    assert len(assignment_kinds(client)) >= 2
    runs = client.get(f"/agents/{alarm['id']}/runs").json()
    assert {r["trigger"] for r in runs} == {"data_changed"}


def test_assignment_notice_auto_save_emits_data_changed_after_commit(
    client: TestClient,
    me: dict[str, str],
    provider: ScriptedProvider,
    pending: dict[str, list[dict[str, Any]]],
) -> None:
    alarm = create_agent(client, me, "class_alarm")
    config = client.get("/templates/assignment_notice").json()["config"]
    save = next(s for s in config["steps"] if s["block"] == "save_assignments")
    save["config"]["confirm_before_save"] = False
    notice = client.post("/agents", json={"config": config}).json()

    provider.queue(
        extracted(
            ({"course": "자료구조", "title": "연결 리스트 구현", "due_at": due(3)}, 0.95),
            ({"course": "자료구조", "title": "낮은 신뢰도", "due_at": due(4)}, 0.3),
        )
    )
    run(client, notice, text="연결 리스트 구현 (자료구조)")
    assert [a["title"] for a in client.get("/assignments").json()] == [
        "[자료구조] 연결 리스트 구현"
    ]
    (low,) = pending["save_assignments"]
    assert low["pending_reason"] == "추출 신뢰도가 낮아 확인이 필요합니다."

    # 블록이 커밋 뒤에 data_changed(assignments)를 발생시켜 수업 알림 계획이 갱신된다.
    def alarm_refreshed() -> bool:
        runs = client.get(f"/agents/{alarm['id']}/runs").json()
        return any(r["trigger"] == "data_changed" and r["status"] == "succeeded" for r in runs)

    wait_for(alarm_refreshed, "수업 알림 에이전트의 data_changed 실행")
    assert len(assignment_kinds(client)) >= 1

    # 같은 공지를 다시 넣어도 과제가 두 번 생기지 않는다.
    provider.queue(
        extracted(({"course": "자료구조", "title": "연결 리스트 구현", "due_at": due(3)}, 0.95))
    )
    run(client, notice, text="연결 리스트 구현 (자료구조)")
    assert len(client.get("/assignments").json()) == 1


def test_assignment_notice_without_llm_saves_nothing(
    client: TestClient, me: dict[str, str]
) -> None:
    """LLM 키가 없으면(autouse 픽스처) 추출 실패로 후보 없이 끝나고 과제는 생기지 않는다."""
    notice = create_agent(client, me, "assignment_notice")
    result = run(client, notice, text="[자료구조] 과제 1 이번 주 금요일까지")
    assert result["error"] is None
    assert client.get("/assignments").json() == []


# --- 설정 편집기 ----------------------------------------------------------------


def test_editor_adds_rpe_field_to_workout(
    client: TestClient, me: dict[str, str], provider: ScriptedProvider
) -> None:
    agent = create_agent(client, me, "workout")
    path = f"/agents/{agent['id']}"
    fake = FakeLLM()
    client.app.dependency_overrides[get_llm_fn] = lambda: fake  # type: ignore[attr-defined]
    rpe = {"key": "rpe", "label": "RPE", "type": "integer"}
    fake.queue(llm_response(op("add", "/collections/0/fields/-", rpe)))

    proposal = client.post(path + "/edit/propose", json={"message": "운동 기록에 RPE 추가해줘"})
    assert proposal.status_code == 200, proposal.text
    body = proposal.json()
    assert body["patch"] == [{"op": "add", "path": "/collections/0/fields/-", "value": rpe}]
    assert body["unsupported"] == []
    assert any("RPE" in line for line in body["diff_summary"]), body["diff_summary"]
    new_fields = [f["key"] for f in body["new_config"]["collections"][0]["fields"]]
    assert new_fields[-1] == "rpe" and len(new_fields) == 7
    # 확정 전에는 설정도 컬렉션도 그대로다(수정안 → diff 미리보기 → 확인 → 새 버전).
    assert client.get(path).json()["config"] == agent["config"]
    assert "rpe" not in {
        f["key"] for f in collection_of(client, agent, "workout")["spec"]["fields"]
    }

    version = client.post(path + "/edit/confirm", json={"proposal_id": body["proposal_id"]}).json()
    assert version["version"] == 2
    saved_fields = {f["key"] for f in collection_of(client, agent, "workout")["spec"]["fields"]}
    assert "rpe" in saved_fields

    # 새 필드는 다음 추출 스키마에 곧바로 들어간다(블록이 실행 때 컬렉션 스키마를 읽는다).
    provider.queue(
        extracted(({"exercise": "벤치", "weight": 80, "sets": 5, "reps": 5, "rpe": 8}, 0.9))
    )
    run(client, agent, text="벤치 80 5x5 RPE 8")
    schema = provider.requests[0].response_schema
    assert schema is not None
    defs = schema.model_json_schema()["$defs"]["ExtractedRecord"]["properties"]["data"]
    assert "rpe" in defs["properties"]


def test_editor_changes_supplement_time_to_nine(client: TestClient, me: dict[str, str]) -> None:
    agent = create_agent(client, me, "supplement")
    path = f"/agents/{agent['id']}"
    fake = FakeLLM()
    client.app.dependency_overrides[get_llm_fn] = lambda: fake  # type: ignore[attr-defined]
    fake.queue(llm_response(op("replace", "/steps/0/config/schedules/0/time", "09:00")))

    body = client.post(path + "/edit/propose", json={"message": "복용 알림 9시로 바꿔줘"}).json()
    assert body["patch"] == [
        {"op": "replace", "path": "/steps/0/config/schedules/0/time", "value": "09:00"}
    ]
    # 요약에 바뀐 시각이 들어 있다(읽기 좋은 문장인지는 아래 xfail 테스트가 따로 본다).
    assert any("08:00" in line and "09:00" in line for line in body["diff_summary"])

    run(client, agent)
    assert {
        seoul_clock(i["fire_at"]) for i in client.get("/notifications/plan").json()["items"]
    } == {"08:00"}
    version = client.post(path + "/edit/confirm", json={"proposal_id": body["proposal_id"]}).json()
    assert version["config"]["steps"][0]["config"]["schedules"][0]["time"] == "09:00"
    # 확정만으로는 알림 계획이 바뀌지 않는다(다음 실행 때 맞춰진다).
    # TODO(w1): 확정 직후 1회 실행이 생기면 이 단언을 9시 기준으로 바꾼다.
    stale = client.get("/notifications/plan").json()["items"]
    assert {seoul_clock(i["fire_at"]) for i in stale} == {"08:00"}
    # 새 버전으로 실행하면 알림 계획이 9시로 바뀌고 8시 알림은 남지 않는다.
    run(client, agent)
    items = client.get("/notifications/plan").json()["items"]
    assert items and {seoul_clock(i["fire_at"]) for i in items} == {"09:00"}
    # 버튼이 기록할 값은 그대로다.
    assert items[0]["actions"][0]["record"]["data"] == {"name": "아침 영양제", "taken": True}
    # 되돌리기도 된다.
    rolled = client.post(path + "/rollback", json={"version": 1}).json()
    assert rolled["config"]["steps"][0]["config"]["schedules"][0]["time"] == "08:00"


# --- 알려진 엔진 한계(기대 동작을 적어 두고, 고쳐지면 XPASS로 알린다) -------------------


@pytest.mark.xfail(
    reason="TODO(w1): runner가 RunOut.output_summary에 records·saved_record_ids를 담지 않는다",
    strict=False,
)
def test_run_summary_exposes_pending_records(
    client: TestClient, me: dict[str, str], provider: ScriptedProvider
) -> None:
    agent = create_agent(client, me, "workout")
    provider.queue(extracted(({"exercise": "벤치", "weight": 80, "sets": 5, "reps": 5}, 0.95)))
    summary = run(client, agent, text="벤치 80 5x5")["output_summary"]
    assert len(summary["records"]) == 1


@pytest.mark.xfail(
    reason="TODO(w2): editor/summary.py가 목록 안 항목(schedules[0].time)을 풀지 못해 "
    "diff_summary가 규칙 목록 전체를 JSON으로 덤프한다",
    strict=False,
)
def test_editor_time_change_summary_is_readable(client: TestClient, me: dict[str, str]) -> None:
    agent = create_agent(client, me, "supplement")
    fake = FakeLLM()
    client.app.dependency_overrides[get_llm_fn] = lambda: fake  # type: ignore[attr-defined]
    fake.queue(llm_response(op("replace", "/steps/0/config/schedules/0/time", "09:00")))
    path = f"/agents/{agent['id']}/edit/propose"
    summary = client.post(path, json={"message": "복용 알림 9시로 바꿔줘"}).json()["diff_summary"]
    assert len(summary) == 1 and len(summary[0]) < 80 and "09:00" in summary[0]
