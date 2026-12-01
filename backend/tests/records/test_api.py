"""기록 API: CRUD, 기간 필터, 페이지네이션, summary 집계, 사용자 분리."""

from typing import Any

from fastapi.testclient import TestClient

from tests.editor.helpers import new_user_headers
from tests.records.helpers import add_record, create_workout_agent, only_collection


def _setup(client: TestClient, headers: dict[str, str]) -> int:
    create_workout_agent(client, headers)
    collection_id: int = only_collection(client, headers)["id"]
    return collection_id


def test_record_crud(client: TestClient, auth_headers: dict[str, str]) -> None:
    cid = _setup(client, auth_headers)
    created = add_record(
        client,
        auth_headers,
        cid,
        {"exercise": " 벤치 ", "weight": 60, "reps": 8},
        occurred_at="2026-12-01T20:00:00+09:00",
    )
    assert created["data"] == {"exercise": "벤치", "weight": 60, "reps": 8}
    assert created["occurred_at"] == "2026-12-01T11:00:00Z"
    assert created["source"] == "manual"
    url = f"/collections/{cid}/records/{created['id']}"

    assert client.get(url, headers=auth_headers).json()["data"]["exercise"] == "벤치"

    patched = client.patch(url, json={"data": {"weight": 62.5, "reps": None}}, headers=auth_headers)
    assert patched.status_code == 200, patched.text
    assert patched.json()["data"] == {"exercise": "벤치", "weight": 62.5}

    bad = client.patch(url, json={"data": {"exercise": None}}, headers=auth_headers)
    assert bad.status_code == 422
    assert bad.json()["detail"]["errors"] == {"exercise": "필수 필드라 비울 수 없습니다."}
    assert client.patch(url, json={"occurred_at": None}, headers=auth_headers).status_code == 422

    moved = client.patch(
        url, json={"occurred_at": "2026-12-02T08:00:00+09:00"}, headers=auth_headers
    )
    assert moved.json()["occurred_at"] == "2026-12-01T23:00:00Z"

    assert client.delete(url, headers=auth_headers).status_code == 204
    assert client.get(url, headers=auth_headers).status_code == 404


def test_create_validation_errors_per_field(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    cid = _setup(client, auth_headers)
    response = client.post(
        f"/collections/{cid}/records",
        json={"data": {"weight": "60", "reps": 8.5, "nope": 1}},
        headers=auth_headers,
    )
    assert response.status_code == 422
    errors = response.json()["detail"]["errors"]
    assert set(errors) == {"exercise", "weight", "reps", "nope"}
    assert "문자열은 받지 않습니다" in errors["weight"]


def test_list_filters_and_pagination(client: TestClient, auth_headers: dict[str, str]) -> None:
    cid = _setup(client, auth_headers)
    for day in range(1, 6):
        add_record(
            client,
            auth_headers,
            cid,
            {"exercise": f"d{day}"},
            occurred_at=f"2026-12-0{day}T09:00:00+09:00",
        )
    url = f"/collections/{cid}/records"
    page = client.get(url, params={"limit": 2, "offset": 1}, headers=auth_headers).json()
    assert page["total"] == 5
    assert [item["data"]["exercise"] for item in page["items"]] == ["d4", "d3"]
    assert (page["limit"], page["offset"]) == (2, 1)

    ranged = client.get(
        url,
        params={"from": "2026-12-02T00:00:00+09:00", "to": "2026-12-04T09:00:00+09:00"},
        headers=auth_headers,
    ).json()
    assert ranged["total"] == 2
    assert [item["data"]["exercise"] for item in ranged["items"]] == ["d3", "d2"]


def test_summary_endpoint(client: TestClient, auth_headers: dict[str, str]) -> None:
    cid = _setup(client, auth_headers)
    rows: list[tuple[str, dict[str, Any]]] = [
        ("2026-11-30T07:00:00+09:00", {"exercise": "a", "minutes": 30, "weight": 50}),  # 월
        ("2026-12-02T07:00:00+09:00", {"exercise": "b", "minutes": 45, "weight": 70}),  # 수
        ("2026-12-02T23:30:00+09:00", {"exercise": "c", "weight": 65.5}),  # 수 밤
        (
            "2026-11-29T23:00:00+09:00",
            {"exercise": "d", "minutes": 99, "weight": 200},
        ),  # 지난주·지난달
    ]
    for at, data in rows:
        add_record(client, auth_headers, cid, data, occurred_at=at)

    response = client.get(
        f"/collections/{cid}/summary", params={"date": "2026-12-02"}, headers=auth_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["date"] == "2026-12-02"
    assert body["period"] is None
    values = {item["label"]: (item["value"], item["count"]) for item in body["items"]}
    assert values == {
        "이번 주 운동": (75, 2),
        "오늘 기록": (2, 2),
        "이번 달 최고 무게": (70, 2),
    }
    week = next(item for item in body["items"] if item["period"] == "week")
    assert week["start"] == "2026-11-29T15:00:00Z"
    assert week["end"] == "2026-12-06T15:00:00Z"
    month = next(item for item in body["items"] if item["period"] == "month")
    assert month["unit"] == "kg"

    weekly = client.get(
        f"/collections/{cid}/summary",
        params={"date": "2026-12-02", "period": "week"},
        headers=auth_headers,
    ).json()
    assert [item["label"] for item in weekly["items"]] == ["이번 주 운동"]
    bad = client.get(f"/collections/{cid}/summary", params={"period": "year"}, headers=auth_headers)
    assert bad.status_code == 422


def test_user_isolation(client: TestClient, auth_headers: dict[str, str]) -> None:
    cid = _setup(client, auth_headers)
    record = add_record(client, auth_headers, cid, {"exercise": "벤치"})
    other = new_user_headers(client)

    assert client.get("/collections", headers=other).json() == []
    assert client.get(f"/collections/{cid}", headers=other).status_code == 404
    assert client.get(f"/collections/{cid}/records", headers=other).status_code == 404
    assert client.get(f"/collections/{cid}/summary", headers=other).status_code == 404
    url = f"/collections/{cid}/records/{record['id']}"
    assert client.get(url, headers=other).status_code == 404
    assert client.patch(url, json={"data": {"reps": 1}}, headers=other).status_code == 404
    assert client.delete(url, headers=other).status_code == 404
    response = client.post(
        f"/collections/{cid}/records", json={"data": {"exercise": "x"}}, headers=other
    )
    assert response.status_code == 404

    # 다른 사용자가 같은 템플릿으로 만든 컬렉션은 별개다.
    other_cid = _setup(client, other)
    assert other_cid != cid
    assert client.get(f"/collections/{other_cid}/records", headers=other).json()["total"] == 0
    # 남의 컬렉션 id로 내 기록을 찾을 수 없다.
    assert (
        client.get(f"/collections/{other_cid}/records/{record['id']}", headers=other).status_code
        == 404
    )
    assert client.get(url, headers=auth_headers).status_code == 200


def test_requires_auth(client: TestClient) -> None:
    assert client.get("/collections").status_code == 401
