"""마이그레이션된 DB로 전체 앱을 기동하고 사용자 동작·실행 결과를 HTTP로 검증한다."""

import json
from collections.abc import Iterator
from datetime import datetime, timedelta
from io import BytesIO
from threading import Event
from typing import Any
from unittest.mock import AsyncMock

import pytest
from apscheduler.events import EVENT_JOB_EXECUTED
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi.testclient import TestClient
from freezegun.api import FrozenDateTimeFactory
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db import get_db
from app.engine import api
from app.engine.block import SEOUL
from app.llm import service as llm_service
from app.llm import usage
from app.llm.providers import ProviderResult
from app.main import create_app
from app.routers.agent_edit import get_llm_fn
from tests.editor.helpers import FakeLLM, create_agent, llm_response, new_user_headers, op


def run(client: TestClient, path: str, **inputs: Any) -> dict[str, Any]:
    response = client.post(path + "/run", json={"input": inputs})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "succeeded", result
    return result


def test_ledger_edit_rollback_and_isolation(client: TestClient) -> None:
    other = new_user_headers(client)
    owner = new_user_headers(client)
    client.headers.update(owner)
    agent = create_agent(client, owner)
    path = f"/agents/{agent['id']}"
    assert [a["id"] for a in client.get("/agents").json()] == [agent["id"]]
    assert client.get(path).json() == agent

    day = datetime.now(SEOUL).date()
    sms = "\n\n".join(
        [
            f"신한카드 승인 {day} 10:00 30,000원 샘플카페",
            f"신한카드 승인 {day} 11:01 9,000원 샘플식당",
            f"신한카드 취소 {day} 12:02 4,000원 샘플카페",
        ]
    )
    initial = run(client, path, sms_text=sms)
    candidates = initial["output_summary"]["pending"]
    amounts = [(30000, "카페"), (9000, "식비"), (-4000, "카페")]
    assert [(c["amount"], c["category"]) for c in candidates] == amounts
    assert client.get("/transactions").json() == []
    confirm = {"candidates": candidates}
    assert client.post("/transactions/confirm", json=confirm, headers=other).status_code == 404
    saved = client.post("/transactions/confirm", json=confirm).json()["saved"]
    assert len(saved) == 3
    transactions = client.get("/transactions").json()
    assert [(t["amount"], t["category"]) for t in reversed(transactions)] == amounts
    duplicate = run(client, path, sms_text=sms)["output_summary"]
    assert not duplicate["pending"] and not duplicate["saved_transaction_ids"]
    assert client.post("/transactions/confirm", json=confirm).json() == {
        "saved": [],
        "skipped_duplicates": 3,
    }
    weekly = client.get(
        "/reports/weekly", params={"week_start": day - timedelta(days=day.weekday())}
    ).json()
    assert weekly["total_spent"] == sum(t["amount"] for t in transactions) == 35000
    assert weekly["transaction_count"] == 3
    assert {v["category"]: v["amount"] for v in weekly["by_category"]} == {
        "카페": 26000,
        "식비": 9000,
    }
    assert weekly["comment"] is None

    fake = FakeLLM()
    client.app.dependency_overrides[get_llm_fn] = lambda: fake
    fake.queue(llm_response(op("add", "/outputs/1/config/category_budgets", {"카페": 30000})))
    proposal = client.post(path + "/edit/propose", json={"message": "카페 한도 3만원으로"}).json()
    assert proposal["diff_summary"] and proposal["base_version"] == 1
    assert client.get(path).json()["config"] == agent["config"]
    confirmation = {"proposal_id": proposal["proposal_id"]}
    assert client.post(path + "/edit/confirm", headers=other, json=confirmation).status_code == 404
    version = client.post(path + "/edit/confirm", json=confirmation).json()
    assert version["version"] == 2
    assert client.get(path).json()["config"] == version["config"]
    edited = run(client, path)
    assert edited["version_id"] == version["id"]
    # 26,000원은 카페 예산 30,000원의 80% 기준을 넘는다.
    assert edited["output_summary"]["push"]["skipped"] == 1
    assert run(client, path)["output_summary"]["push"]["skipped"] == 0

    assert [v["version"] for v in client.get(path + "/versions").json()] == [2, 1]
    rolled = client.post(path + "/rollback", json={"version": 1}).json()
    assert rolled["config"] == agent["config"] and rolled["version"] == 3
    assert client.get(path).json()["current_version"] == 3
    # 이전 한도였다면 카페 32,000원에서 새로운 100% 알림이 생긴다.
    topup = run(client, path, sms_text=f"신한카드 승인 {day} 13:03 6,000원 샘플카페")
    confirmed = client.post(
        "/transactions/confirm", json={"candidates": topup["output_summary"]["pending"]}
    )
    assert confirmed.json()["saved"][0]["amount"] == 6000
    changed = client.get(path + "/runs?limit=1").json()[0]
    assert changed["trigger"] == "data_changed" and changed["status"] == "succeeded"
    assert changed["output_summary"]["push"]["skipped"] == 0
    restored = run(client, path)
    assert (
        restored["version_id"] == rolled["id"] and not restored["output_summary"]["push"]["skipped"]
    )
    assert client.get(path + "/runs?limit=1").json() == [restored]

    assert client.get("/agents", headers=other).json() == []
    assert client.get("/transactions", headers=other).json() == []
    assert client.get("/reports/weekly", headers=other).json()["total_spent"] == 0
    for method, endpoint, body in [
        ("GET", path, None),
        ("PATCH", path, {"enabled": False}),
        ("DELETE", path, None),
        ("POST", path + "/run", {"input": {}}),
        ("GET", path + "/runs", None),
        ("POST", path + "/edit/propose", {"message": "카페 한도"}),
        ("GET", path + "/versions", None),
        ("POST", path + "/rollback", {"version": 1}),
        ("GET", f"/transactions/{saved[0]['id']}", None),
    ]:
        assert client.request(method, endpoint, json=body, headers=other).status_code == 404

    assert client.patch(path, json={"name": "생활비", "enabled": False}).json()["name"] == "생활비"
    assert client.post(path + "/run", json={}).status_code == 404
    assert client.patch(path, json={"enabled": True}).json()["enabled"]
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404
    # SQLite에서 id를 재사용해도 삭제 전 버전·실행이 다른 사용자에게 넘어가면 안 된다.
    new = create_agent(client, other)
    assert new["current_version"] == 1
    assert client.get(f"/agents/{new['id']}/runs", headers=other).json() == []


def test_no_key_and_upload_validation(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = new_user_headers(client)
    client.headers.update(owner)
    agent = create_agent(client, owner)
    path = f"/agents/{agent['id']}"
    output = run(
        client, path, sms_text="신한카드 승인 2026/12/01 10:01 123원 무명상호\n\n잘못된 문자"
    )["output_summary"]
    assert output["pending"][0]["category"] == "기타"
    assert output["parse_failures"] == [
        {"message_index": 2, "reason": "[①카드사] 지원하는 카드사를 찾을 수 없습니다."}
    ]

    image = BytesIO()
    Image.new("RGB", (8, 8)).save(image, "PNG")
    file = {"file": ("sample.png", image.getvalue(), "image/png")}
    upload = path + "/run/upload"
    data = {"kind": "receipt_image"}
    assert (
        client.post(upload, data=data, files=file, headers=new_user_headers(client)).status_code
        == 404
    )
    response = client.post(upload, data=data, files=file)
    assert response.status_code == 200 and response.json()["status"] == "skipped_llm"
    assert client.get(path + "/runs").json()[0]["id"] == response.json()["id"]
    assert (
        client.post(upload, data=data, files={"file": ("x.png", b"wrong", "image/png")}).status_code
        == 422
    )
    assert client.post(upload, json={"input": {}}).status_code == 422
    assert client.post(path + "/run", json={"input": {"pending": []}}).status_code == 422
    monkeypatch.setattr(api, "get_settings", lambda: Settings(max_upload_bytes=8))
    assert client.post(upload, data=data, files=file).status_code == 413

    config = {"name": "리포트", "outputs": [{"block": "weekly_report"}]}
    report_agent = client.post("/agents", json={"config": config}).json()
    report = run(client, f"/agents/{report_agent['id']}")["output_summary"]["report"]
    assert report["comment"] is None and report["total_spent"] == 0


def test_daily_limit_skips_run_and_returns_message(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(_env_file=None, daily_llm_limit_krw=1)
    monkeypatch.setattr(usage, "get_settings", lambda: settings)
    provider = AsyncMock()
    provider.complete.return_value = ProviderResult("요약", "claude-haiku-5-5", 10_000, 2_000)
    monkeypatch.setattr(llm_service, "get_provider", lambda _: provider)
    client.headers.update(new_user_headers(client))
    agent = client.post(
        "/agents", json={"config": {"name": "요약", "steps": [{"block": "llm_summarize"}]}}
    )
    assert agent.status_code == 201, agent.text
    path = f"/agents/{agent.json()['id']}"

    run(client, path, text="오늘의 기록")
    response = client.post(path + "/run", json={"input": {"text": "다른 기록"}})
    assert response.status_code == 200
    skipped = response.json()
    assert (skipped["status"], skipped["error"]) == ("skipped_llm", "오늘 AI 사용량을 다 썼어요")
    assert client.get(path + "/runs?limit=1").json() == [skipped]
    edit = client.post(path + "/edit/propose", json={"message": "이름을 바꿔 주세요"})
    assert (edit.status_code, edit.json()) == (503, {"detail": "오늘 AI 사용량을 다 썼어요"})
    provider.complete.assert_awaited_once()


def test_receipt_matches_statement_and_report_comment_is_scoped(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = new_user_headers(client)
    other = new_user_headers(client)
    client.headers.update(owner)
    path = f"/agents/{create_agent(client, owner)['id']}"
    today = datetime.now(SEOUL).date()
    csv = f"이용일시,가맹점,금액\n{today} 10:25,샘플카페,5000".encode()
    response = client.post(
        path + "/run/upload",
        data={"kind": "statement_file"},
        files={"file": ("card.csv", csv, "text/csv")},
    )
    pending = response.json()["output_summary"]["pending"]
    saved = client.post("/transactions/confirm", json={"candidates": pending}).json()["saved"]
    assert len(saved) == 1 and saved[0]["source"] == "csv"

    provider = AsyncMock()
    lines = ["이번 주 지출은 5천원이에요.", "카페에서 결제했어요.", "거래는 한 건이에요."]
    provider.complete.side_effect = [
        ProviderResult(
            json.dumps({"occurred_at": f"{today}T10:25:37", "merchant": "샘플카페", "total": 5000}),
            "claude-opus-5-5",
            10,
            5,
        ),
        ProviderResult(json.dumps({"lines": lines}), "claude-haiku-5-5", 10, 5),
    ]
    monkeypatch.setattr(llm_service, "get_provider", lambda _: provider)
    picture = BytesIO()
    Image.new("RGB", (8, 8)).save(picture, "WEBP")
    receipt = client.post(
        path + "/run/upload",
        data={"kind": "receipt_image"},
        files={"file": ("r.webp", picture.getvalue(), "image/webp")},
    ).json()
    assert receipt["status"] == "succeeded"
    assert receipt["output_summary"]["pending"] == []
    assert len(client.get("/transactions").json()) == 1

    config = {"name": "리포트", "steps": [{"block": "weekly_report"}]}
    report_agent = client.post("/agents", json={"config": config}).json()
    report = run(client, f"/agents/{report_agent['id']}")["output_summary"]["report"]
    assert report["comment"] == "\n".join(lines)
    assert client.get("/reports/weekly").json()["comment"] == report["comment"]
    assert client.get("/reports/weekly", headers=other).json()["comment"] is None
    assert client.get("/usage/summary").json()["calls"] == 2


def test_catalog_and_invalid_editor_config(client: TestClient) -> None:
    owner = new_user_headers(client)
    client.headers.update(owner)
    catalog = {b["name"]: b for b in client.get("/blocks").json()}
    agent = create_agent(client, owner)
    for step in agent["config"]["steps"] + agent["config"]["outputs"]:
        meta = catalog[step["block"]]
        assert meta["description"] and meta["config_schema"]["additionalProperties"] is False
        assert set(step["config"]) <= meta["config_schema"]["properties"].keys()
    fake = FakeLLM()
    client.app.dependency_overrides[get_llm_fn] = lambda: fake
    for field, value in [("unknown", 1), ("use_llm", "false")]:
        patch = llm_response(op("add", f"/steps/3/config/{field}", value))
        fake.queue(patch, patch)
        path = f"/agents/{agent['id']}"
        assert client.post(path + "/edit/propose", json={"message": "분류 변경"}).status_code == 422
        assert [v["version"] for v in client.get(path + "/versions").json()] == [1]


def test_schedule_data_changes(client: TestClient) -> None:
    other = new_user_headers(client)
    owner = new_user_headers(client)
    client.headers.update(owner)
    agent = create_agent(client, owner, "class_alarm")
    day = datetime.now(SEOUL) + timedelta(days=2)
    course = client.post(
        "/courses",
        json={
            "name": "자료구조",
            "weekday": day.weekday(),
            "start_time": "10:00",
            "end_time": "11:00",
        },
    ).json()
    assignment = client.post(
        "/assignments",
        json={"course_id": course["id"], "title": "기말 과제", "due_at": day.isoformat()},
    ).json()
    items = client.get("/notifications/plan").json()["items"]
    ids = {i["plan_id"] for i in items}
    assert {"class", "assignment"} <= {i["kind"] for i in items}
    assert len(ids) == len(items)
    runs = client.get(f"/agents/{agent['id']}/runs").json()
    assert [(r["trigger"], r["status"]) for r in runs] == [("data_changed", "succeeded")] * 2
    assignment_path = f"/assignments/{assignment['id']}"
    assert client.patch(assignment_path, json={"done": False}).status_code == 200
    assert client.get("/notifications/plan").json()["items"] == items
    assert client.get("/notifications/plan", headers=other).json()["items"] == []
    assert client.get(assignment_path, headers=other).status_code == 404
    assert client.get(f"/courses/{course['id']}", headers=other).status_code == 404
    assert client.patch(assignment_path, json={"done": True}).status_code == 200
    assert all(i["kind"] != "assignment" for i in client.get("/notifications/plan").json()["items"])


def test_restart_runs_enabled_schedule_once(
    session_factory: sessionmaker[Session],
    scheduler: AsyncIOScheduler,
    frozen_clock: FrozenDateTimeFactory,
) -> None:

    def test_db() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    def new_client() -> TestClient:
        app = create_app()
        app.dependency_overrides[get_db] = test_db
        return TestClient(app)

    with new_client() as client:
        owner = new_user_headers(client)
        client.headers.update(owner)
        config = {"name": "예약", "triggers": [{"type": "schedule", "cron": "* * * * *"}] * 2}
        enabled, disabled, toggled = [
            client.post("/agents", json={"config": config}).json()["id"] for _ in range(3)
        ]
        assert client.patch(f"/agents/{disabled}", json={"enabled": False}).status_code == 200

    with new_client() as client:
        client.headers.update(owner)
        # 같은 프로세스 안에서 껐다 켠 뒤 다시 꺼도 그 작업은 실행되지 않는다.
        for flag in (False, True, False):
            assert client.patch(f"/agents/{toggled}", json={"enabled": flag}).status_code == 200
        toggled_history = client.get(f"/agents/{toggled}/runs").json()
        path = f"/agents/{enabled}/runs"
        before = {r["id"] for r in client.get(path).json()}
        disabled_history = client.get(f"/agents/{disabled}/runs").json()
        executed = Event()
        scheduler.add_listener(lambda _: executed.set(), EVENT_JOB_EXECUTED)
        frozen_clock.tick(timedelta(minutes=1))
        scheduler.wakeup()
        assert executed.wait(timeout=5), "앱 재기동 후 예약 실행이 발생하지 않았습니다."
        new = [r for r in client.get(path).json() if r["id"] not in before]
        assert new and new[0]["status"] == "succeeded"
        assert client.get(f"/agents/{toggled}/runs").json() == toggled_history
        assert len(new) == 1 and new[0]["trigger"] == "schedule"
        assert client.get(f"/agents/{disabled}/runs").json() == disabled_history
