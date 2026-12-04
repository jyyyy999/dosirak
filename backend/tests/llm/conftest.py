"""LLM 테스트 공용 픽스처. 실제 프로바이더·네트워크는 쓰지 않는다(FakeProvider)."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.llm import service
from app.llm.providers import ProviderError, ProviderRequest, ProviderResult
from app.llm.settings import LLMSettings
from app.models import Agent, User

_LLM_ENV = (
    "LLM_PROVIDER",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "LLM_MODEL_SMALL",
    "LLM_MODEL_VISION",
    "LLM_MODEL_SMART",
    "LLM_MODEL_COMPOSE",
)


def make_settings(**overrides: Any) -> LLMSettings:
    """.env를 읽지 않는 테스트용 설정."""
    return LLMSettings(_env_file=None, **overrides)  # type: ignore[call-arg]


@pytest.fixture(autouse=True)
def isolated_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """개발자 .env·환경변수의 실제 키가 테스트에 섞이지 않게 한다. 기본은 키 없음."""
    for name in _LLM_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(service, "get_llm_settings", lambda: make_settings())


@pytest.fixture
def use_settings(monkeypatch: pytest.MonkeyPatch) -> Callable[..., LLMSettings]:
    def apply(**overrides: Any) -> LLMSettings:
        settings = make_settings(**overrides)
        monkeypatch.setattr(service, "get_llm_settings", lambda: settings)
        return settings

    return apply


@dataclass
class FakeProvider:
    """넣어 둔 결과를 순서대로 돌려주는 프로바이더."""

    results: list[ProviderResult | ProviderError] = field(default_factory=list)
    requests: list[ProviderRequest] = field(default_factory=list)
    name: str = "fake"

    async def complete(self, request: ProviderRequest) -> ProviderResult:
        self.requests.append(request)
        if not self.results:
            raise AssertionError("예상하지 못한 프로바이더 호출")
        result = self.results.pop(0)
        if isinstance(result, ProviderError):
            raise result
        return result


@pytest.fixture
def provider(
    monkeypatch: pytest.MonkeyPatch, use_settings: Callable[..., LLMSettings]
) -> FakeProvider:
    """키가 있는 anthropic 설정 + FakeProvider."""
    use_settings(anthropic_api_key="test-key")
    fake = FakeProvider()
    monkeypatch.setattr(service, "get_provider", lambda settings: fake)
    return fake


@dataclass
class Ctx:
    user_id: int
    agent_id: int | None
    db: Session


@pytest.fixture
def user(db: Session) -> User:
    user = User(device_token="t" * 64)
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def agent(db: Session, user: User) -> Agent:
    agent = Agent(user_id=user.id, name="가계부")
    db.add(agent)
    db.commit()
    return agent


@pytest.fixture
def ctx(db: Session, user: User, agent: Agent) -> Ctx:
    return Ctx(user_id=user.id, agent_id=agent.id, db=db)
