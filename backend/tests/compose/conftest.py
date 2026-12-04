"""말로 반찬 만들기 테스트 픽스처.

LLM은 항상 가짜이고, 시각은 2026-12-07(월) 09:00 서울로 고정한다.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from freezegun.api import FrozenDateTimeFactory

from app.compose.store import ComposeStore, compose_store, get_compose_store
from app.editor import scheduling
from app.routers.agent_edit import get_llm_fn
from tests.editor.helpers import FakeClock, FakeLLM

NOW = "2026-12-07T00:00:00Z"  # 서울 09:00

DIET: dict[str, Any] = {
    "key": "diet",
    "name": "식단",
    "fields": [
        {"key": "name", "label": "이름", "type": "text", "required": True},
        {"key": "kind", "label": "종류", "type": "select", "options": ["식사", "약", "영양제"]},
        {"key": "at", "label": "시각", "type": "datetime"},
        {"key": "done", "label": "먹음", "type": "bool"},
    ],
}
SHIFTS: dict[str, Any] = {
    "key": "shifts",
    "name": "알바 근무",
    "fields": [
        {"key": "start", "label": "출근", "type": "datetime", "required": True},
        {"key": "end", "label": "퇴근", "type": "datetime"},
        {"key": "checked", "label": "출근 확인", "type": "bool"},
    ],
}
WORKOUT: dict[str, Any] = {
    "key": "workout",
    "name": "운동",
    "fields": [
        {"key": "exercise", "label": "운동", "type": "text", "required": True},
        {"key": "minutes", "label": "시간", "type": "integer", "unit": "분"},
        {"key": "planned_at", "label": "예정", "type": "datetime"},
        {"key": "done", "label": "완료", "type": "bool"},
    ],
}
TASKS: dict[str, Any] = {
    "key": "tasks",
    "name": "할 일",
    "fields": [
        {"key": "title", "label": "제목", "type": "text", "required": True},
        {"key": "due", "label": "마감", "type": "datetime"},
        {"key": "done", "label": "완료", "type": "bool"},
    ],
}
FRIDGE = {"diet": DIET, "shifts": SHIFTS, "workout": WORKOUT, "tasks": TASKS}


@pytest.fixture(autouse=True)
def nine_am(frozen_clock: FrozenDateTimeFactory) -> Iterator[FrozenDateTimeFactory]:
    frozen_clock.move_to(NOW)
    yield frozen_clock


@pytest.fixture(autouse=True)
def rescheduled(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    monkeypatch.setattr(scheduling, "_engine_reschedule", lambda: calls.append)
    return calls


@pytest.fixture(autouse=True)
def clear_global_store() -> Iterator[None]:
    yield
    compose_store.clear()


@pytest.fixture
def fake_llm(client: TestClient) -> FakeLLM:
    fake = FakeLLM()
    client.app.dependency_overrides[get_llm_fn] = lambda: fake  # type: ignore[attr-defined]
    return fake


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def store(client: TestClient, clock: FakeClock) -> ComposeStore:
    test_store = ComposeStore(clock=clock)
    client.app.dependency_overrides[get_compose_store] = lambda: test_store  # type: ignore[attr-defined]
    return test_store


def fill_fridge(
    client: TestClient, headers: dict[str, str], keys: tuple[str, ...] = tuple(FRIDGE)
) -> dict[str, int]:
    """냉장고 기록마다 그 기록을 가진 반찬을 하나씩 만든다. key → 반찬 id."""
    agents = {}
    for key in keys:
        spec = FRIDGE[key]
        response = client.post(
            "/agents",
            json={"config": {"name": spec["name"] + " 기록", "collections": [spec]}},
            headers=headers,
        )
        assert response.status_code == 201, response.text
        agents[key] = response.json()["id"]
    return agents
