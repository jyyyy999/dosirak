"""고정된 서울 시각에서 템플릿 설치부터 기록·버튼·편집기까지 검증한다."""

import pytest

from app.templates import load_template
from tests.editor.helpers import llm_response, new_user_headers, op
from tests.records.helpers import (
    add_record,
    confirm,
    create_workout_agent,
    only_collection,
    propose,
    workout_config,
)


def install(client, headers, config):
    agent = create_workout_agent(client, headers, config)
    return agent["id"], only_collection(client, headers)["id"]


def test_reminder_lifecycle(client, auth_headers, frozen_clock):
    frozen_clock.move_to("2026-12-07T20:00:00+09:00")
    cfg = load_template("todo")
    aid, cid = install(client, auth_headers, cfg)
    due = "2026-12-07T22:30:00+09:00"
    first, second = [
        add_record(client, auth_headers, cid, {"title": t, "due": due}) for t in ["책", "장보기"]
    ]

    def plans():
        return client.get("/notifications/plan", headers=auth_headers).json()["items"]

    def for_book():
        return [p for p in plans() if p["title"] == "책 마감이에요"]

    def press(plan, button):
        return client.post(
            "/notifications/actions",
            headers=auth_headers,
            json={"plan_id": plan["plan_id"], "action_id": button},
        ).json()

    before = for_book()
    assert [p["fire_at"] for p in before[:4]] == [
        "2026-12-07T13:20:00Z",
        "2026-12-07T13:30:00Z",
        "2026-12-07T22:30:00Z",
        "2026-12-07T23:00:00Z",
    ]
    assert [a["id"] for a in before[0]["actions"]] == ["done", "snooze"]
    assert client.post(f"/agents/{aid}/run", headers=auth_headers, json={"data": {}}).is_success
    assert for_book() == before
    frozen_clock.move_to("2026-12-07T22:20:00+09:00")
    book_url = f"/collections/{cid}/records/{first['id']}"
    assert press(before[0], "snooze")["record_id"] == first["id"]
    assert press(before[0], "snooze")["status"] == "duplicate"
    assert (
        client.get(book_url, headers=auth_headers).json()["data"]["due"]
        == "2026-12-07T13:40:00+00:00"
    )
    after_snooze = for_book()
    assert after_snooze[0]["fire_at"] == "2026-12-07T13:30:00Z"
    frozen_clock.move_to("2026-12-07T22:30:00+09:00")
    assert press(after_snooze[0], "done")["status"] == "recorded"
    assert client.get(book_url, headers=auth_headers).json()["data"]["done"] is True
    assert not for_book()
    assert plans()
    url = f"/collections/{cid}/records/{second['id']}"
    assert client.patch(url, headers=auth_headers, json={"data": {"done": True}}).is_success
    assert not plans()
    assert client.patch(url, headers=auth_headers, json={"data": {"done": False}}).is_success
    assert plans()
    assert client.delete(url, headers=auth_headers).is_success
    assert not plans()


def test_view_filters_sort_limit_and_owner(client, auth_headers, frozen_clock):
    frozen_clock.move_to("2026-12-07T08:00:00+09:00")
    config = load_template("todo")
    collection = config["collections"][0]
    cases = [
        ("due", "오늘", None, ["b", "c"]),
        ("due", "이번주", None, ["b", "c", "d"]),
        ("due", "지남", None, ["a", "b"]),
        ("due", "비어있음", None, ["e"]),
        ("title", "=", "b", ["b"]),
        ("title", "!=", "c", ["a", "b", "d", "e"]),
        ("title", "<", "c", ["a", "b"]),
        ("title", ">", "c", ["d", "e"]),
    ]
    for i, (field, op_, value, _) in enumerate(cases):
        collection["views"].append(
            {
                "key": f"v{i}",
                "label": op_,
                "filter": [{"field": field, "op": op_, "value": value}],
                "sort": [{"field": "title"}],
                "limit": 2,
            }
        )
    _, cid = install(client, auth_headers, config)
    for title, due in zip(
        "abcde", ["06T23:59", "07T00:00", "07T08:00", "13T23:59", None], strict=True
    ):
        add_record(
            client,
            auth_headers,
            cid,
            {"title": title, "due": f"2026-12-{due}:00+09:00" if due else None},
        )
    url = f"/collections/{cid}/views/"
    for i, (_, _, _, expected) in enumerate(cases):
        page = client.get(url + f"v{i}", headers=auth_headers).json()
        assert [r["data"]["title"] for r in page["items"]] == expected[:2]
        assert page["total"] == len(expected)
    assert only_collection(client, auth_headers)["spec"]["views"][0]["pin"]
    assert client.get(url + "today", headers=new_user_headers(client)).status_code == 404
    assert client.get(url + "unknown", headers=auth_headers).status_code == 404
    collection["views"][0]["filter"][0]["op"] = "contains"
    assert client.post("/agents", json={"config": config}, headers=auth_headers).status_code == 422


def formula_config(formula):
    config = workout_config()
    fields = config["collections"][0]["fields"]
    fields.extend(
        [
            {"key": "start", "label": "출근", "type": "datetime"},
            {"key": "end", "label": "퇴근", "type": "datetime"},
            {"key": "hours", "label": "근무", "type": "computed", "formula": formula},
        ]
    )
    return config


@pytest.mark.parametrize(
    ("source", "error"),
    [
        ("__import__('os')", "허용"),
        ("weight.real", "허용"),
        ("weight[0]", "허용되지 않는 문자"),
        ("(" * 40 + "weight" + ")" * 40, "중첩 깊이"),
        ("1+" * 600, "1024자까지"),
        ("hours+1", "순환"),
        ("other+1", "없는 필드"),
        ("avg(1,)", "필드"),
    ],
)
def test_invalid_formulas(client, auth_headers, source, error):
    resp = client.post("/agents", json={"config": formula_config(source)}, headers=auth_headers)
    assert resp.status_code == 422
    assert error in resp.text


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("if(횟수 > 1, round(avg(2,3) * 2 - 1 / 2,1), 1/0)", 4.5),
        ("weighted_avg(10,1,20,3)", 17.5),
        ("sum(min(2,3),max(3,4),count(횟수,메모))", 7),
        ("date_diff(퇴근,출근,'시간')", 8),
        ("퇴근 - 출근 - 30", 450),
    ],
)
def test_formula_results(client, auth_headers, source, expected):
    _, cid = install(client, auth_headers, formula_config(source))
    data = {
        "exercise": "작업",
        "reps": 3,
        "start": "2026-12-07T09:00:00+09:00",
        "end": "2026-12-07T17:00:00+09:00",
    }
    assert add_record(client, auth_headers, cid, data)["data"]["hours"] == expected


@pytest.mark.parametrize(("source", "error"), [("1 / 횟수", "0으로"), ("종목 * 3", "숫자")])
def test_formula_value_errors(client, auth_headers, source, error):
    _, cid = install(client, auth_headers, formula_config(source))
    resp = client.post(
        f"/collections/{cid}/records",
        headers=auth_headers,
        json={"data": {"exercise": "작업", "reps": 0}},
    )
    assert resp.status_code == 422 and error in resp.text


def test_summary_and_formula_edit(client, auth_headers, fake_llm, store):
    cfg = formula_config("minutes")
    cfg["collections"][0]["display"]["summaries"] = [
        {
            "agg": "weighted_avg",
            "field": "hours",
            "weight_field": "reps",
            "period": "day",
            "label": "가중 평균",
        },
        {
            "agg": "goal_seek",
            "field": "hours",
            "target": 60,
            "total_count": 4,
            "period": "day",
            "label": "목표 역산",
        },
    ]
    aid, cid = install(client, auth_headers, cfg)
    for minutes, reps in [(30, 1), (90, 3)]:
        row = add_record(
            client, auth_headers, cid, {"exercise": "작업", "minutes": minutes, "reps": reps}
        )
    summary = client.get(f"/collections/{cid}/summary", headers=auth_headers).json()["items"]
    assert [(s["value"], s["count"]) for s in summary] == [(75, 2), (60, 2)]
    path = "/collections/0/fields/7/formula"
    fake_llm.queue(llm_response(op("replace", path, "minutes - 30")))
    proposal = propose(client, auth_headers, aid, "휴게시간 30분 빼줘").json()
    assert "계산식 minutes → minutes - 30" in proposal["diff_summary"][0]
    assert "date_diff" in fake_llm.calls[0]["messages"][0]["content"]
    assert confirm(client, auth_headers, aid, proposal["proposal_id"]).is_success
    url = f"/collections/{cid}/records/{row['id']}"
    assert client.get(url, headers=auth_headers).json()["data"]["hours"] == 60
    assert client.patch(url, headers=auth_headers, json={"data": {"hours": 123}}).status_code == 422


def test_refresh_after_offline_gap(client, auth_headers, frozen_clock):
    frozen_clock.move_to("2026-12-07T12:00:00+09:00")
    config = load_template("todo")
    config["triggers"] = []
    _, cid = install(client, auth_headers, config)
    add_record(client, auth_headers, cid, {"title": "반납", "due": "2026-12-07T13:00:00+09:00"})
    frozen_clock.move_to("2026-12-21T07:59:00+09:00")
    plans = client.get("/notifications/plan", headers=auth_headers).json()["items"]
    assert plans[0]["fire_at"] == "2026-12-20T23:00:00Z"


def test_dependency_cycle_and_summary_boundaries(client, auth_headers):
    cfg = formula_config("second + 1")
    coll = cfg["collections"][0]
    coll["fields"].append(
        {"key": "second", "label": "단계", "type": "computed", "formula": "hours * 2"}
    )
    bad = client.post("/agents", headers=auth_headers, json={"config": cfg})
    assert bad.status_code == 422 and "순환" in bad.text
    coll["fields"][-1]["formula"] = "minutes"
    coll["display"]["summaries"] = [
        {
            "field": "hours",
            "agg": "weighted_avg",
            "weight_field": "reps",
            "label": "가중",
            "period": "week",
        },
        {
            "field": "hours",
            "agg": "goal_seek",
            "target": 60,
            "total_count": 1,
            "label": "목표",
            "period": "week",
        },
    ]
    _, cid = install(client, auth_headers, cfg)
    row = add_record(client, auth_headers, cid, {"exercise": "운동", "minutes": 30, "reps": 0})
    assert row["data"]["hours"] == 31
    items = client.get(f"/collections/{cid}/summary", headers=auth_headers).json()["items"]
    assert [item["value"] for item in items] == [None, None]


def test_default_escalation_offsets(client, auth_headers, frozen_clock):
    frozen_clock.move_to("2026-12-07T09:00:00+09:00")
    _, cid = install(client, auth_headers, load_template("todo"))
    add_record(client, auth_headers, cid, {"title": "전화", "due": "2026-12-07T12:00:00+09:00"})
    plans = client.get("/notifications/plan", headers=auth_headers).json()["items"]
    assert [p["fire_at"] for p in plans[:6]] == [
        "2026-12-07T02:50:00Z",
        "2026-12-07T03:00:00Z",
        "2026-12-07T03:30:00Z",
        "2026-12-07T04:00:00Z",
        "2026-12-07T06:00:00Z",
        "2026-12-07T23:00:00Z",
    ]


@pytest.mark.parametrize(("score", "expected"), [(59.999, None), (60, 100), (80, 80)])
def test_goal_seek_maximum(client, auth_headers, score, expected):
    cfg = workout_config()
    cfg["collections"][0]["display"]["summaries"] = [
        {
            "field": "weight",
            "agg": "goal_seek",
            "target": 80,
            "total_count": 2,
            "max_value": 100,
            "label": "목표",
            "period": "day",
        }
    ]
    _, cid = install(client, auth_headers, cfg)
    add_record(client, auth_headers, cid, {"exercise": "운동", "weight": score})
    summary = client.get(f"/collections/{cid}/summary", headers=auth_headers).json()["items"][0]
    assert (summary["value"], summary["count"]) == (expected, 1)


@pytest.mark.parametrize(
    ("message", "operation", "value"),
    [
        ("할 일 재알림 간격 1시간으로", "/steps/3/config/escalation", [60]),
        (
            "오늘 보기에 우선순위 높음만",
            "/collections/0/views/0/filter/-",
            {"field": "priority", "op": "=", "value": "높음"},
        ),
    ],
)
def test_todo_editor_requests(
    client, auth_headers, fake_llm, store, frozen_clock, message, operation, value
):
    frozen_clock.move_to("2026-12-07T10:00:00+09:00")
    aid, cid = install(client, auth_headers, load_template("todo"))
    for priority in ("낮음", "높음"):
        add_record(
            client,
            auth_headers,
            cid,
            {"title": priority, "priority": priority, "due": "2026-12-07T12:00:00+09:00"},
        )
    fake_llm.queue(llm_response(op("add", operation, value)))
    response = propose(client, auth_headers, aid, message)
    assert response.is_success, response.text
    proposal = response.json()
    assert proposal["diff_summary"]
    assert confirm(client, auth_headers, aid, proposal["proposal_id"]).is_success
    if operation.endswith("escalation"):
        items = client.get("/notifications/plan", headers=auth_headers).json()["items"]
        assert [p["fire_at"] for p in items if p["title"] == "높음 마감이에요"][:4] == [
            "2026-12-07T02:50:00Z",
            "2026-12-07T03:00:00Z",
            "2026-12-07T04:00:00Z",
            "2026-12-07T05:00:00Z",
        ]
    else:
        items = client.get(f"/collections/{cid}/views/today", headers=auth_headers).json()["items"]
        assert [row["data"]["priority"] for row in items] == ["높음"]
