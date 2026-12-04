"""강의 요약·구독 관리 템플릿 앱을 HTTP로 끝까지 검증한다.

강의: 만들기 → 녹음(JSON base64) 실행 → 받아쓰기(가짜 STT, 25MB 초과 분할 경로) → 20분 조각 요약
(가짜 LLM, map-reduce) → 강의 노트 저장 → (설정 확정 후) 노션 페이지 생성(가짜 노션 API).
구독: 거래 입력(data_changed 실행) → 구독 감지·기록 갱신 → 결제 전날 알림 계획 → 매월 1일 합계 푸시.

실제 LLM·STT·노션·네트워크는 쓰지 않는다. 실행 시각은 runner.utcnow를 고정해 정한다.
"""

import asyncio
import base64
import functools
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.blocks.integrations import notion
from app.editor.schemas import LLMPatchOperation
from app.engine import runner
from app.engine.block import SEOUL
from app.engine.runner import run_agent
from app.llm import service as llm_service
from app.llm import stt
from app.llm.audio import split_for_upload
from app.llm.providers import ProviderRequest, ProviderResult
from app.llm.stt import STTSettings
from app.llm.stt_providers import STTRequest, STTResult, STTSegmentResult
from app.models import RunTrigger
from app.routers.agent_edit import get_llm_fn
from app.schemas.data import PushItem
from tests.editor.helpers import FakeLLM, create_agent, llm_response, new_user_headers, op
from tests.integrations.helpers import PARENT, FakeNotion
from tests.llm.audio_samples import make_silence, make_tone

LECTURE_SUMMARY = (
    "## 핵심 개념\n| 개념 | 설명 |\n|---|---|\n| 스택(Stack) | 후입선출 |\n"
    "## 교수님 강조\n- ⭐ 스택 오버플로는 시험에 나온다\n"
    "## 예상문제\n1. 스택과 큐(Queue)의 차이는? — 꺼내는 순서"
)


# --- 도우미 -----------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 2, 1, 5, tzinfo=UTC)  # 수요일 10:05 서울

    def __call__(self) -> datetime:
        return self.now

    def set(self, *args: int) -> None:
        self.now = datetime(*args, tzinfo=SEOUL).astimezone(UTC)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fixed = Clock()
    monkeypatch.setattr(runner, "utcnow", fixed)
    return fixed


@dataclass
class LectureLLM:
    """요약 블록의 프롬프트를 보고 답하는 LLM 공급자. 부분 요약(map)과 최종 요약을 구분한다."""

    name: str = "lecture"
    requests: list[ProviderRequest] = field(default_factory=list)

    async def complete(self, request: ProviderRequest) -> ProviderResult:
        self.requests.append(request)
        system = str(request.messages[0]["content"])
        text = "- 부분 요약" if "한 부분(" in system else LECTURE_SUMMARY
        return ProviderResult(text, "claude-haiku-5-5", 100, 50)

    def kinds(self) -> list[str]:
        return [
            "map" if "한 부분(" in str(r.messages[0]["content"]) else "reduce"
            for r in self.requests
        ]


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> LectureLLM:
    fake = LectureLLM()
    monkeypatch.setattr(llm_service, "get_provider", lambda _settings: fake)
    return fake


@dataclass
class PartSTT:
    """조각마다 '조각N 설명.' 한 구간을 돌려주는 STT."""

    name: str = "fake-stt"
    requests: list[STTRequest] = field(default_factory=list)

    async def transcribe(self, request: STTRequest) -> STTResult:
        index = len(self.requests)
        self.requests.append(request)
        text = f"조각{index} 설명입니다."
        return STTResult(text, request.model, [STTSegmentResult(1.0, 5.0, text)])


@pytest.fixture
def stt_provider(monkeypatch: pytest.MonkeyPatch) -> PartSTT:
    fake = PartSTT()
    settings = STTSettings(_env_file=None, openai_api_key="test")  # type: ignore[call-arg]
    monkeypatch.setattr(stt, "get_stt_settings", lambda: settings)
    monkeypatch.setattr(stt, "get_stt_provider", lambda _settings: fake)
    return fake


@pytest.fixture
def no_notion(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(token: str) -> Any:
        raise AssertionError("노션이 꺼져 있으면 노션을 부르지 않아야 합니다.")

    monkeypatch.setattr(notion, "make_client", forbidden)


@pytest.fixture
def fake_notion(monkeypatch: pytest.MonkeyPatch) -> FakeNotion:
    fake = FakeNotion()
    settings = notion.NotionSettings(_env_file=None, notion_token="secret-token")  # type: ignore[call-arg]
    monkeypatch.setattr(notion, "get_notion_settings", lambda: settings)
    original = notion.make_client
    transport = httpx.MockTransport(fake.handler)
    monkeypatch.setattr(notion, "make_client", lambda token: original(token, transport))
    return fake


@pytest.fixture
def pushes(monkeypatch: pytest.MonkeyPatch) -> list[PushItem]:
    sent: list[PushItem] = []

    async def capture(token: str | None, items: Any) -> dict[str, int]:
        sent.extend(items)
        return {"accepted": 0, "failed": 0, "skipped": len(items)}

    monkeypatch.setattr(runner, "send_push", capture)
    return sent


@pytest.fixture
def me(client: TestClient) -> dict[str, str]:
    headers = new_user_headers(client)
    client.headers.update(headers)
    return headers


def audio_input(content: bytes, filename: str = "lecture.m4a", **extra: Any) -> dict[str, Any]:
    return {
        "filename": filename,
        "content_type": "audio/mp4",
        "data_base64": base64.b64encode(content).decode(),
        "recorded_at": "2026-12-02T10:01:00+09:00",
        **extra,
    }


def run(client: TestClient, agent: dict[str, Any], **inputs: Any) -> dict[str, Any]:
    response = client.post(f"/agents/{agent['id']}/run", json={"input": inputs})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def collection_of(client: TestClient, agent: dict[str, Any], key: str) -> dict[str, Any]:
    rows = client.get("/collections", params={"agent_id": agent["id"]}).json()
    (found,) = [c for c in rows if c["key"] == key]
    return found  # type: ignore[no-any-return]


def records_of(client: TestClient, collection: dict[str, Any]) -> list[dict[str, Any]]:
    page = client.get(f"/collections/{collection['id']}/records").json()
    return page["items"]  # type: ignore[no-any-return]


def add_course(client: TestClient, name: str, weekday: int, start: str, end: str) -> None:
    body = {"name": name, "weekday": weekday, "start_time": start, "end_time": end}
    response = client.post("/courses", json=body)
    assert response.status_code == 201, response.text


def confirm_config(client: TestClient, agent: dict[str, Any], *ops: LLMPatchOperation) -> None:
    """설정 바꾸기: 편집기 수정안(가짜 LLM) → diff 미리보기 → 확인 → 새 버전."""
    fake = FakeLLM()
    client.app.dependency_overrides[get_llm_fn] = lambda: fake  # type: ignore[attr-defined]
    fake.queue(llm_response(*ops))
    path = f"/agents/{agent['id']}"
    proposal = client.post(path + "/edit/propose", json={"message": "과목 추가하고 노션 켜줘"})
    assert proposal.status_code == 200, proposal.text
    body = proposal.json()
    assert body["unsupported"] == [] and body["diff_summary"]
    version = client.post(path + "/edit/confirm", json={"proposal_id": body["proposal_id"]})
    assert version.status_code == 200, version.text
    assert version.json()["version"] == 2


NOTION_ON = (
    op("replace", "/steps/5/config/enabled", True),
    op("replace", "/steps/5/config/parent_page_id", PARENT),
)


def usage_by_block(client: TestClient) -> dict[str, dict[str, Any]]:
    summary = client.get("/usage/summary", params={"month": "2026-12"}).json()
    return {item["key"]: item for item in summary["by_block"]}


# --- 강의 요약 ------------------------------------------------------------------


def test_lecture_recording_is_transcribed_summarized_and_saved(
    client: TestClient,
    me: dict[str, str],
    clock: Clock,
    llm: LectureLLM,
    stt_provider: PartSTT,
    no_notion: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    add_course(client, "자료구조", 2, "10:00", "11:15")
    agent = create_agent(client, me, "lecture_summary")
    notes = collection_of(client, agent, "lecture_notes")
    assert [f["label"] for f in notes["spec"]["fields"]] == ["날짜", "과목", "요약", "원문 길이"]

    # 41분 녹음. 업로드 한도를 낮춰 25MB 초과 녹음과 같은 분할 경로(10분 조각)를 탄다.
    content = make_silence("m4a", 41 * 60)
    monkeypatch.setattr(
        stt, "split_for_upload", functools.partial(split_for_upload, max_bytes=len(content) - 1)
    )
    result = run(client, agent, audio=audio_input(content))
    assert result["status"] == "succeeded", result

    assert len(stt_provider.requests) == 5  # 0·10·20·30·40분 조각
    # 20분 조각 3개(0~20, 20~40, 40~41분)를 부분 요약한 뒤 한 번 합친다.
    assert llm.kinds() == ["map", "map", "map", "reduce"]
    assert "0:40:00~0:41:00" in str(llm.requests[2].messages[0]["content"])
    reduce_input = str(llm.requests[3].messages[1]["content"])
    assert reduce_input.startswith("[0:00:00~0:20:00]\n- 부분 요약")

    (note,) = records_of(client, notes)
    assert note["data"] == {
        "date": "2026-12-02",
        "course": "기타",  # 템플릿 선택지는 '기타'뿐: 시간표 과목명은 요약 첫 줄에 남긴다
        "summary": f"과목: 자료구조\n\n{LECTURE_SUMMARY}",
        "duration_min": 41,
    }
    assert note["occurred_at"].startswith("2026-12-02T01:01:00")  # 녹음 시작 시각(UTC)
    assert note["source"] == "agent"

    usage = usage_by_block(client)
    assert (usage["voice_input"]["calls"], usage["voice_input"]["cost_krw"]) == (5, 357)
    assert usage["llm_summarize"]["calls"] == 4

    summary = client.get(
        f"/collections/{notes['id']}/summary", params={"period": "week", "date": "2026-12-02"}
    ).json()
    assert {i["label"]: i["value"] for i in summary["items"]} == {
        "이번 주 강의": 1,
        "이번 주 녹음": 41,
    }


def test_lecture_with_course_option_and_notion_on(
    client: TestClient,
    me: dict[str, str],
    clock: Clock,
    llm: LectureLLM,
    stt_provider: PartSTT,
    fake_notion: FakeNotion,
    pushes: list[PushItem],
) -> None:
    add_course(client, "자료구조", 2, "10:00", "11:15")
    agent = create_agent(client, me, "lecture_summary")

    confirm_config(
        client,
        agent,
        op("replace", "/collections/0/fields/1/options", ["자료구조", "기타"]),
        op("replace", "/steps/2/config/style_examples", ["## 핵심 개념\n(내 노트 예시)"]),
        *NOTION_ON,
    )
    result = run(client, agent, audio=audio_input(make_tone("wav", 3), filename="a.wav"))
    assert result["status"] == "succeeded", result

    # 짧은 녹음은 조각 하나라 요약도 한 번. 내 노트 예시가 프롬프트에 들어간다.
    (request,) = llm.requests
    assert "내 노트 예시" in str(request.messages[0]["content"])
    (note,) = records_of(client, collection_of(client, agent, "lecture_notes"))
    assert note["data"]["course"] == "자료구조"
    assert note["data"]["summary"] == LECTURE_SUMMARY
    assert note["data"]["duration_min"] == 1  # 3초도 1분으로 센다

    assert fake_notion.created_titles() == ["수업정리", "자료구조", "2026-12-02"]
    *_, (_, _, page) = fake_notion.posts()
    assert [b["type"] for b in page["children"]][:2] == ["heading_2", "table"]
    assert pushes == []  # 성공하면 따로 알리지 않는다


def test_lecture_notion_failure_keeps_note_and_pushes(
    client: TestClient,
    me: dict[str, str],
    clock: Clock,
    llm: LectureLLM,
    stt_provider: PartSTT,
    fake_notion: FakeNotion,
    pushes: list[PushItem],
) -> None:
    agent = create_agent(client, me, "lecture_summary")

    confirm_config(client, agent, *NOTION_ON)
    fake_notion.status = 401
    result = run(client, agent, audio=audio_input(make_tone("m4a", 2)))
    assert result["status"] == "succeeded", result
    assert len(records_of(client, collection_of(client, agent, "lecture_notes"))) == 1
    (push,) = pushes
    assert push.title == "노션으로 보내지 못했어요" and "토큰" in push.body


def test_lecture_without_stt_key_is_skipped_and_saves_nothing(
    client: TestClient,
    me: dict[str, str],
    clock: Clock,
    llm: LectureLLM,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = STTSettings(_env_file=None, openai_api_key=None)  # type: ignore[call-arg]
    monkeypatch.setattr(stt, "get_stt_settings", lambda: settings)
    agent = create_agent(client, me, "lecture_summary")
    result = run(client, agent, audio=audio_input(make_tone("m4a", 2)))
    assert result["status"] == "skipped_llm"
    assert "OPENAI_API_KEY" in result["error"]
    assert llm.requests == []
    assert records_of(client, collection_of(client, agent, "lecture_notes")) == []


def test_lecture_rejects_unsupported_audio(
    client: TestClient, me: dict[str, str], clock: Clock, stt_provider: PartSTT
) -> None:
    agent = create_agent(client, me, "lecture_summary")
    result = run(client, agent, audio=audio_input(b"OggS not supported", filename="a.ogg"))
    assert result["status"] == "failed"
    assert "m4a, mp3, wav" in result["error"]
    assert stt_provider.requests == []


def test_lecture_accepts_pasted_transcript_text(
    client: TestClient, me: dict[str, str], clock: Clock, llm: LectureLLM, no_notion: None
) -> None:
    agent = create_agent(client, me, "lecture_summary")
    result = run(client, agent, text="오늘은 스택을 배웠다. 교수님이 시험에 나온다고 하셨다.")
    assert result["status"] == "succeeded", result
    (note,) = records_of(client, collection_of(client, agent, "lecture_notes"))
    assert note["data"] == {"date": "2026-12-02", "course": "기타", "summary": LECTURE_SUMMARY}


# --- 구독 관리 ------------------------------------------------------------------


def add_tx(client: TestClient, merchant: str, amount: int, *when: int) -> None:
    body = {
        "occurred_at": datetime(*when, 12, tzinfo=SEOUL).isoformat(),
        "amount": amount,
        "merchant": merchant,
    }
    response = client.post("/transactions", json=body)  # 저장 후 data_changed로 에이전트 실행
    assert response.status_code == 201, response.text


def plan(client: TestClient, clock: Clock) -> list[dict[str, Any]]:
    """지금(고정 시각)부터 울릴 알림 계획. 지난 계획은 버튼 처리를 위해 며칠 남아 있다."""
    params = {"from": clock.now.isoformat(), "to": "2027-02-01T00:00:00+09:00"}
    return client.get("/notifications/plan", params=params).json()["items"]  # type: ignore[no-any-return]


def seoul_time(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(SEOUL).strftime("%m-%d %H:%M")


def test_subscription_detection_reminder_and_monthly_digest(
    client: TestClient, me: dict[str, str], clock: Clock, pushes: list[PushItem]
) -> None:
    clock.set(2026, 12, 2, 12)
    agent = create_agent(client, me, "subscription")
    subs = collection_of(client, agent, "subscriptions")

    for month, amount in ((9, 17_000), (10, 17_500), (11, 16_900)):  # 금액 소폭 변동
        add_tx(client, "NETFLIX.COM", amount, 2026, month, 15)
    for month in (9, 10, 11):
        add_tx(client, "멜론", 10_900, 2026, month, 28)
    add_tx(client, "교보문고", 32_000, 2026, 11, 3)  # 1회성
    add_tx(client, "유튜브 프리미엄", 14_900, 2026, 10, 20)  # 2회뿐
    add_tx(client, "유튜브 프리미엄", 14_900, 2026, 11, 20)
    for day in (3, 10, 17, 24):  # 매주 가는 카페
        add_tx(client, "스타벅스", 4_500, 2026, 11, day)

    rows = {r["data"]["service"]: r for r in records_of(client, subs)}
    assert {name: r["data"] for name, r in rows.items()} == {
        "NETFLIX.COM": {
            "service": "NETFLIX.COM",
            "amount": 16_900,
            "billing_day": 15,
            "next_payment_date": "2026-12-15",
        },
        "멜론": {
            "service": "멜론",
            "amount": 10_900,
            "billing_day": 28,
            "next_payment_date": "2026-12-28",
        },
    }

    # 결제 전날 21시 알림(폰이 GET /notifications/plan으로 받아 로컬 알림으로 예약)
    items = plan(client, clock)
    assert [(i["title"], seoul_time(i["fire_at"]), i["kind"]) for i in items] == [
        ("내일 NETFLIX.COM 결제일이에요", "12-14 21:00", "reminder"),
        ("내일 멜론 결제일이에요", "12-27 21:00", "reminder"),
    ]
    assert items[0]["body"] == "16,900원이 12월 15일에 결제될 예정이에요."
    assert items[0]["deeplink"] == f"dosirak://collections/{subs['id']}"

    # 12월 결제가 들어오면 같은 기록을 갱신하고 다음 달 알림으로 바꾼다.
    clock.set(2026, 12, 15, 13)
    add_tx(client, "NETFLIX.COM", 17_000, 2026, 12, 15)
    clock.set(2026, 12, 28, 13)
    add_tx(client, "멜론", 10_900, 2026, 12, 28)
    rows = {r["data"]["service"]: r for r in records_of(client, subs)}
    assert len(rows) == 2
    assert rows["NETFLIX.COM"]["data"]["amount"] == 17_000
    assert rows["NETFLIX.COM"]["data"]["next_payment_date"] == "2027-01-15"
    assert [(i["title"], seoul_time(i["fire_at"])) for i in plan(client, clock)] == [
        ("내일 NETFLIX.COM 결제일이에요", "01-14 21:00"),
        ("내일 멜론 결제일이에요", "01-27 21:00"),
    ]

    # 1월 1일 00:10 예약 실행이 구독 기록을 이번 달로 옮기고, 09:00 출력이 합계를 푸시한다.
    clock.set(2027, 1, 1, 0, 10)
    run_row = asyncio.run(run_agent(agent["id"], RunTrigger.SCHEDULE, {}))
    assert run_row.status == "succeeded", run_row.error
    clock.set(2027, 1, 1, 9, 0)
    run_row = asyncio.run(run_agent(agent["id"], RunTrigger.SCHEDULE, {}, output_index=0))
    assert run_row.status == "succeeded", run_row.error
    (push,) = pushes
    assert push.title == "이번 달 구독 합계"
    assert push.body == "이번 달 구독 합계 27900원 · 구독 수 2건"
    assert push.deeplink == f"dosirak://collections/{subs['id']}"


def test_subscription_template_runs_daily_and_on_transactions(client: TestClient) -> None:
    config = client.get("/templates/subscription", headers=new_user_headers(client)).json()
    triggers = config["config"]["triggers"]
    assert {"type": "data_changed", "entity": "transactions", "internal": True} in triggers
    assert any(t["type"] == "schedule" and t["cron"] == "10 0 * * *" for t in triggers)
    (output,) = config["config"]["outputs"]
    assert output["trigger"]["cron"] == "0 9 1 * *"
