"""라우터 골격 계약: 인증 필요, 미구현 엔드포인트는 501, 템플릿 API 동작."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.templates import load_template

TX = {"occurred_at": "2026-12-01T12:00:00+09:00", "amount": 12000, "merchant": "김밥천국"}
COURSE = {"name": "자료구조", "weekday": 0, "start_time": "09:00", "end_time": "10:15"}
ASSIGNMENT = {"title": "과제 1", "due_at": "2026-12-03T23:59:00+09:00"}
CANDIDATE = {**TX, "source": "sms"}

# (method, path, json body)
SKELETON_ROUTES: list[tuple[str, str, dict[str, Any] | None]] = [
    ("GET", "/agents", None),
    ("POST", "/agents", {"template_key": "ledger"}),
    ("GET", "/agents/1", None),
    ("PATCH", "/agents/1", {"enabled": False}),
    ("DELETE", "/agents/1", None),
    ("POST", "/agents/1/run", {"input": {"sms_text": "[Web발신] 테스트"}}),
    ("GET", "/agents/1/runs", None),
    ("POST", "/agents/1/edit/propose", {"message": "예산을 40만원으로"}),
    ("POST", "/agents/1/edit/confirm", {"proposal_id": "p1"}),
    ("GET", "/agents/1/versions", None),
    ("POST", "/agents/1/rollback", {"version": 1}),
    ("GET", "/transactions", None),
    ("POST", "/transactions", TX),
    ("GET", "/transactions/1", None),
    ("PATCH", "/transactions/1", {"memo": "점심"}),
    ("DELETE", "/transactions/1", None),
    ("POST", "/transactions/confirm", {"candidates": [CANDIDATE]}),
    ("GET", "/courses", None),
    ("POST", "/courses", COURSE),
    ("GET", "/courses/1", None),
    ("PATCH", "/courses/1", {"room": "공학관 101"}),
    ("DELETE", "/courses/1", None),
    ("GET", "/assignments", None),
    ("POST", "/assignments", ASSIGNMENT),
    ("GET", "/assignments/1", None),
    ("PATCH", "/assignments/1", {"done": True}),
    ("DELETE", "/assignments/1", None),
    ("GET", "/reports/weekly", None),
    ("GET", "/reports/monthly", None),
    ("GET", "/usage/summary", None),
    ("GET", "/notifications/plan", None),
]


@pytest.mark.parametrize(("method", "path", "body"), SKELETON_ROUTES)
def test_skeleton_routes_require_auth(
    client: TestClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    assert client.request(method, path, json=body).status_code == 401


# 구현이 끝난 엔드포인트는 501 검사에서 뺀다(동작 테스트는 각 담당 테스트에 있다).
IMPLEMENTED_ROUTES: set[tuple[str, str]] = {
    # W2: tests/editor, tests/llm
    ("POST", "/agents"),
    ("POST", "/agents/1/edit/propose"),
    ("POST", "/agents/1/edit/confirm"),
    ("GET", "/agents/1/versions"),
    ("POST", "/agents/1/rollback"),
    ("GET", "/usage/summary"),
    # W5: app/blocks/ledger_report/tests
    ("GET", "/reports/weekly"),
    ("GET", "/reports/monthly"),
    # W6: tests/schedule
    ("GET", "/courses"),
    ("POST", "/courses"),
    ("GET", "/courses/1"),
    ("PATCH", "/courses/1"),
    ("DELETE", "/courses/1"),
    ("GET", "/assignments"),
    ("POST", "/assignments"),
    ("GET", "/assignments/1"),
    ("PATCH", "/assignments/1"),
    ("DELETE", "/assignments/1"),
    ("GET", "/notifications/plan"),
}
UNIMPLEMENTED_ROUTES = [r for r in SKELETON_ROUTES if (r[0], r[1]) not in IMPLEMENTED_ROUTES]


@pytest.mark.parametrize(("method", "path", "body"), UNIMPLEMENTED_ROUTES)
def test_skeleton_routes_return_501(
    client: TestClient,
    auth_headers: dict[str, str],
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    response = client.request(method, path, json=body, headers=auth_headers)
    assert response.status_code == 501, response.text


def test_run_upload_returns_501(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.post(
        "/agents/1/run/upload",
        data={"kind": "statement_file"},
        files={"file": ("card.csv", b"date,amount\n", "text/csv")},
        headers=auth_headers,
    )
    assert response.status_code == 501


def test_request_schema_rejects_float_amount(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post("/transactions", json={**TX, "amount": 1200.5}, headers=auth_headers)
    assert response.status_code == 422


def test_request_schema_rejects_naive_datetime(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post(
        "/transactions", json={**TX, "occurred_at": "2026-12-01T12:00:00"}, headers=auth_headers
    )
    assert response.status_code == 422


def test_agent_create_requires_exactly_one_source(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post("/agents", json={}, headers=auth_headers)
    assert response.status_code == 422


def test_templates_api(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.get("/templates", headers=auth_headers)
    assert response.status_code == 200
    keys = {item["key"] for item in response.json()}
    assert {"ledger", "class_alarm"} <= keys

    response = client.get("/templates/ledger", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["config"]["name"] == load_template("ledger")["name"]

    assert client.get("/templates/nope", headers=auth_headers).status_code == 404


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_openapi_has_all_contract_paths(client: TestClient) -> None:
    paths = set(client.get("/openapi.json").json()["paths"])
    expected = {path.replace("/1", "/{x}") for _, path, _ in SKELETON_ROUTES}
    normalized = {
        "/".join("{x}" if part.startswith("{") else part for part in p.split("/")) for p in paths
    }
    assert expected <= normalized
