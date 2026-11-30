"""편집기 테스트 공용 픽스처. LLM은 항상 가짜(FakeLLM)이고 실제 네트워크를 쓰지 않는다."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.blocks import load_blocks
from app.editor import scheduling
from app.editor.proposals import ProposalStore, get_proposal_store, proposal_store
from app.engine.block import BLOCK_REGISTRY
from app.routers.agent_edit import get_llm_fn
from tests.editor.helpers import FakeClock, FakeLLM
from tests.editor.stub_blocks import STUB_BLOCKS


@pytest.fixture(autouse=True)
def stub_registry() -> Iterator[None]:
    """레지스트리를 가짜 블록(+echo)으로 바꾼다. 실제 블록 구현과 무관하게 테스트가 돈다."""
    load_blocks()  # 앱 lifespan의 load_blocks가 나중에 새로 등록하지 않도록 먼저 import해 둔다.
    saved = dict(BLOCK_REGISTRY)
    BLOCK_REGISTRY.clear()
    if "echo" in saved:
        BLOCK_REGISTRY["echo"] = saved["echo"]
    BLOCK_REGISTRY.update({cls.name: cls for cls in STUB_BLOCKS})
    yield
    BLOCK_REGISTRY.clear()
    BLOCK_REGISTRY.update(saved)


@pytest.fixture(autouse=True)
def clear_global_proposals() -> Iterator[None]:
    yield
    proposal_store.clear()


@pytest.fixture(autouse=True)
def rescheduled(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """W1 reschedule_agent 대신 호출된 agent_id를 기록한다."""
    calls: list[int] = []
    monkeypatch.setattr(scheduling, "_engine_reschedule", lambda: calls.append)
    return calls


@pytest.fixture
def fake_llm(client: TestClient) -> FakeLLM:
    fake = FakeLLM()
    client.app.dependency_overrides[get_llm_fn] = lambda: fake  # type: ignore[attr-defined]
    return fake


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def store(client: TestClient, clock: FakeClock) -> ProposalStore:
    test_store = ProposalStore(clock=clock)
    client.app.dependency_overrides[get_proposal_store] = lambda: test_store  # type: ignore[attr-defined]
    return test_store
