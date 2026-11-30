"""LLM 래퍼·데이터 키·설정 계약."""

from datetime import datetime

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.llm import LLMUnavailable, call_llm
from app.schemas.data import NotificationPlanItem, TransactionCandidate


async def test_call_llm_without_key_raises_llm_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 구현(W2) 이후: 키가 없으면 LLMUnavailable. 자세한 테스트는 tests/llm/.
    from app.llm import service
    from app.llm.settings import LLMSettings

    monkeypatch.setattr(
        service, "get_llm_settings", lambda: LLMSettings(_env_file=None, anthropic_api_key=None)
    )

    class Ctx:
        user_id = 1
        agent_id = None
        db = None

    with pytest.raises(LLMUnavailable):
        await call_llm(Ctx(), "categorize", [{"role": "user", "content": "x"}], "small")  # type: ignore[arg-type]


def test_llm_unavailable_is_exception() -> None:
    assert issubclass(LLMUnavailable, Exception)


def test_transaction_candidate_amount_must_be_int() -> None:
    base = {"occurred_at": "2026-12-01T03:00:00Z", "merchant": "카페", "source": "sms"}
    assert TransactionCandidate.model_validate({**base, "amount": -4500}).amount == -4500
    with pytest.raises(ValidationError):
        TransactionCandidate.model_validate({**base, "amount": 4500.0})
    with pytest.raises(ValidationError):
        TransactionCandidate.model_validate({**base, "amount": "4500"})


def test_candidate_requires_aware_datetime() -> None:
    with pytest.raises(ValidationError):
        TransactionCandidate(
            occurred_at=datetime(2026, 12, 1), amount=1000, merchant="x", source="manual"
        )


def test_notification_kind_validated() -> None:
    with pytest.raises(ValidationError):
        NotificationPlanItem.model_validate(
            {"plan_id": "x", "fire_at": "2026-12-01T00:00:00Z", "title": "t", "kind": "bogus"}
        )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgres://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),
        ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("sqlite:///./dosirak.db", "sqlite:///./dosirak.db"),
    ],
)
def test_database_url_normalized(raw: str, expected: str) -> None:
    assert Settings(database_url=raw).database_url == expected
