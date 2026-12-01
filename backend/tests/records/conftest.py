"""기록 저장소 테스트 픽스처. LLM은 항상 가짜(FakeLLM)이고 실제 네트워크를 쓰지 않는다."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.editor import scheduling
from app.editor.proposals import ProposalStore, get_proposal_store
from app.routers.agent_edit import get_llm_fn
from tests.editor.helpers import FakeLLM


@pytest.fixture(autouse=True)
def rescheduled(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    monkeypatch.setattr(scheduling, "_engine_reschedule", lambda: calls.append)
    return calls


@pytest.fixture
def fake_llm(client: TestClient) -> FakeLLM:
    fake = FakeLLM()
    client.app.dependency_overrides[get_llm_fn] = lambda: fake  # type: ignore[attr-defined]
    return fake


@pytest.fixture
def store(client: TestClient) -> Iterator[ProposalStore]:
    test_store = ProposalStore()
    client.app.dependency_overrides[get_proposal_store] = lambda: test_store  # type: ignore[attr-defined]
    yield test_store
    test_store.clear()
