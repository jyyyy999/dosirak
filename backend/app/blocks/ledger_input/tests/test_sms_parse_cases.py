"""실제로 읽지 못했던 문자 사례: 토스 페이스페이 알림, 원화 금액 없는 신한 해외승인.

이름·카드번호는 가짜다(홍*동, 끝자리 1234).
"""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any

import pytest
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.blocks.ledger_ai.service import confirm_pending, save_candidates
from app.blocks.ledger_input.card_company import CARD_SENDERS, SENDER_PATTERNS
from app.blocks.ledger_input.common import ParsedCandidate
from app.blocks.ledger_input.sms_parse import (
    CARD_EVENTS,
    DEFAULT_FOREIGN_RATES,
    EVENT_PATTERNS,
    PARSE_FAILURES,
    SmsParseBlock,
    SmsParseConfig,
    messages,
    validate_card_tables,
)
from app.engine.block import RunContext, get_block, merge_step_output
from app.models import Agent, AgentRun, AgentVersion, TransactionSource, User
from app.schemas.data import DataKey

NOW = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)  # 한국 시간 2026-12-01 12:00

PAYFACE = (
    "1. 26,000원 결제\n\n[Web발신]\n페이스페이 (신한은행) · 단박왕돈까스\n\n\n\n"
    "이 링크를 눌러 토스 앱에서 확인해주세요.\n확인하기 >\n"
)
OVERSEAS = "[Web발신]\n신한체크해외승인 홍*동(1234) 11/15 18:50\n22.00 달러 (US)ANTHROPIC CLAUDE SU"
NORMAL = "[Web발신]\n신한카드(1234)승인 홍*동 12,000원 일시불 11/15 12:00 샘플상점"
NOV_15_1850 = datetime(2026, 11, 15, 9, 50, tzinfo=UTC)


async def parse(
    text: str, now: datetime = NOW, config: SmsParseConfig | None = None
) -> tuple[list[ParsedCandidate], list[Any]]:
    block = SmsParseBlock()
    with Session() as db:
        ctx = RunContext(1, db, None, now)
        output = await block.run(ctx, {DataKey.SMS_TEXT: text}, config or SmsParseConfig())
    return output[DataKey.TRANSACTIONS], output[PARSE_FAILURES]


async def parse_one(text: str, **kwargs: Any) -> ParsedCandidate:
    candidates, failures = await parse(text, **kwargs)
    assert failures == []
    assert len(candidates) == 1
    return candidates[0]


async def test_payface_notification() -> None:
    candidate = await parse_one(PAYFACE)
    assert candidate.amount == 26000
    assert candidate.merchant == "단박왕돈까스"
    assert candidate.payment_method == "페이스페이(신한은행)"
    assert candidate.source is TransactionSource.SMS
    # 일시가 없으니 붙여넣은 시각을 쓰고, 추정 표시와 메모를 남긴다.
    assert candidate.occurred_at == NOW
    assert candidate.occurred_at_estimated is True
    assert candidate.amount_estimated is False
    assert candidate.memo == "일시 추정(붙여넣은 시각)"
    assert candidate.pending_reason == "시각을 추정했어요"
    # 안내 문구가 가맹점이나 실패로 새어 나오지 않는다.
    assert "링크" not in candidate.merchant


async def test_payface_cancellation_is_negative() -> None:
    candidate = await parse_one(
        "2) 26,000원 결제취소\n[Web발신]\n페이스페이 (신한은행) · 단박왕돈까스"
    )
    assert candidate.amount == -26000
    assert candidate.merchant == "단박왕돈까스"


async def test_overseas_approval_without_won_amount() -> None:
    candidate = await parse_one(OVERSEAS)
    assert candidate.occurred_at == NOV_15_1850
    assert candidate.occurred_at_estimated is False
    # 22.00 달러 × 환율 1,450원 = 31,900원(추정)
    assert candidate.amount == 31900
    assert candidate.amount_estimated is True
    assert candidate.merchant == "ANTHROPIC CLAUDE SU"
    assert candidate.payment_method == "신한카드"
    assert candidate.memo == "USD 22.00 · 환율 추정 1,450원 · (US)"
    assert candidate.pending_reason == "금액을 추정했어요"


async def test_status_attached_to_card_name_and_masked_name_not_merchant() -> None:
    # "신한체크해외승인"처럼 공백 없이 붙어도 읽고, "홍*동(1234)"는 가맹점이 되지 않는다.
    candidate = await parse_one("신한체크해외승인 홍*동(1234) 11/15 18:50\n$22.00 SHOP ABC")
    assert candidate.merchant == "SHOP ABC"
    assert candidate.amount == 31900


async def test_payface_overseas_and_normal_pasted_together() -> None:
    text = f"{PAYFACE}\n{OVERSEAS}\n\n{NORMAL}"
    candidates, failures = await parse(text)
    assert failures == []
    assert [(c.merchant, c.amount) for c in candidates] == [
        ("단박왕돈까스", 26000),
        ("ANTHROPIC CLAUDE SU", 31900),
        ("샘플상점", 12000),
    ]
    assert [c.occurred_at_estimated for c in candidates] == [True, False, False]
    assert [c.amount_estimated for c in candidates] == [False, True, False]
    assert candidates[2].memo == "일시불"
    assert candidates[2].pending_reason is None


async def test_pasted_without_web_markers_or_blank_lines() -> None:
    text = (
        "1. 26,000원 결제\n페이스페이 (신한은행) · 단박왕돈까스\n"
        "이 링크를 눌러 토스 앱에서 확인해주세요.\n"
        "확인하기 >\n신한체크해외승인 홍*동(1234) 11/15 18:50\n22.00 달러 (US)ANTHROPIC CLAUDE SU\n"
        "신한카드(1234)승인 홍*동 12,000원 일시불 11/15 12:00 샘플상점"
    )
    candidates, failures = await parse(text)
    assert failures == []
    assert [c.merchant for c in candidates] == ["단박왕돈까스", "ANTHROPIC CLAUDE SU", "샘플상점"]


def test_messages_drop_notice_lines_and_join_headline() -> None:
    assert list(messages(PAYFACE)) == ["페이스페이 (신한은행) · 단박왕돈까스\n1. 26,000원 결제"]


async def test_headline_does_not_swallow_a_complete_message() -> None:
    # 뒤 문자가 자기 금액을 가진 완결된 문자면 묶지 않는다. 앞의 줄만 따로 실패한다.
    text = "1. 26,000원 결제\n\n[Web발신]\n신한카드 승인 12/31 23:58 12,000원 샘플상점"
    candidates, failures = await parse(text, now=datetime(2027, 1, 1, tzinfo=UTC))
    assert [c.amount for c in candidates] == [12000]
    assert [f["message_index"] for f in failures] == [1]
    assert failures[0]["reason"].startswith("[①카드사]")


# --- 중복 처리 -------------------------------------------------------------------------


def date_hash(date: str, amount: int, merchant: str) -> str:
    return sha256(f"{date}|{amount}|{merchant}".encode()).hexdigest()


async def test_estimated_time_dedup_hash_uses_seoul_date() -> None:
    first = await parse_one(PAYFACE, now=NOW)
    later = await parse_one(PAYFACE, now=NOW + timedelta(hours=5))  # 같은 날 다른 시각
    assert first.dedup_hash == later.dedup_hash == date_hash("2026-12-01", 26000, "단박왕돈까스")
    # UTC로는 11/30이지만 한국 날짜는 12/01이다.
    early_kst = await parse_one(PAYFACE, now=datetime(2026, 11, 30, 16, 30, tzinfo=UTC))
    assert early_kst.dedup_hash == first.dedup_hash
    next_day = await parse_one(PAYFACE, now=NOW + timedelta(days=1))
    assert next_day.dedup_hash != first.dedup_hash


async def test_exact_time_dedup_hash_stays_minute_based() -> None:
    candidate = await parse_one(OVERSEAS)
    expected = sha256(b"2026-11-15T09:50+00:00|31900|" + b"anthropicclaudesu").hexdigest()
    assert candidate.dedup_hash == expected


async def test_same_payface_pasted_twice_is_saved_once(db: Session, user: User) -> None:
    save = get_block("save_transactions")
    config = save.parse_config({"confirm_before_save": False})
    parser = SmsParseBlock()

    async def run_at(now: datetime) -> dict[str, Any]:
        ctx = RunContext(user.id, db, None, now)
        data: dict[str, Any] = {DataKey.SMS_TEXT: PAYFACE}
        data = merge_step_output(parser, data, await parser.run(ctx, data, SmsParseConfig()))
        return merge_step_output(save, data, await save.run(ctx, data, config))

    first = await run_at(NOW)
    # 추정값은 설정과 상관없이 자동 저장하지 않고 확인 대기로 보낸다.
    assert first[DataKey.SAVED_TRANSACTION_IDS] == []
    [pending] = first[DataKey.PENDING]
    assert jsonable_encoder(pending)["occurred_at_estimated"] is True

    # 사용자가 확인해 저장한 뒤, 같은 알림을 다른 시각에 다시 붙여넣는다.
    assert len(save_candidates(db, user.id, [pending]).saved) == 1
    second = await run_at(NOW + timedelta(hours=3))
    assert second[DataKey.PENDING] == []
    assert second[DataKey.SAVED_TRANSACTION_IDS] == []


# --- 외화 ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("foreign", "amount", "memo"),
    [
        ("22.00 달러", 31900, "USD 22.00 · 환율 추정 1,450원 · (US)"),
        ("USD 22.00", 31900, "USD 22.00 · 환율 추정 1,450원 · (US)"),
        ("$22.00", 31900, "USD 22.00 · 환율 추정 1,450원 · (US)"),
        ("22.00USD", 31900, "USD 22.00 · 환율 추정 1,450원 · (US)"),
        ("1,000 엔", 9500, "JPY 1,000 · 환율 추정 9.5원 · (US)"),
        ("¥1,000", 9500, "JPY 1,000 · 환율 추정 9.5원 · (US)"),
        ("10.00 유로", 15500, "EUR 10.00 · 환율 추정 1,550원 · (US)"),
        ("€10.00", 15500, "EUR 10.00 · 환율 추정 1,550원 · (US)"),
    ],
)
async def test_foreign_currency_notations(foreign: str, amount: int, memo: str) -> None:
    text = f"신한체크해외승인 홍*동(1234) 11/15 18:50\n{foreign} (US)SHOP ABC"
    candidate = await parse_one(text)
    assert candidate.amount == amount
    assert candidate.amount_estimated is True
    assert candidate.memo == memo
    assert candidate.merchant == "SHOP ABC"


async def test_foreign_cancellation_is_negative() -> None:
    candidate = await parse_one(
        "신한카드 해외승인취소 홍*동(1234) 11/15 18:50\n22.00 달러 (US)SHOP"
    )
    assert candidate.amount == -31900


async def test_foreign_amount_rounds_half_up_to_integer_won() -> None:
    candidate = await parse_one("신한카드 해외승인 11/15 18:50\nUSD 0.01 SHOP")
    assert candidate.amount == 15  # 14.5원 → 15원
    assert isinstance(candidate.amount, int)


async def test_won_label_is_preferred_over_estimate() -> None:
    text = (
        "신한체크해외승인 홍*동(1234) 11/15 18:50\n22.00 달러\n"
        "원화환산금액 31,500원\n(US)ANTHROPIC CLAUDE SU"
    )
    candidate = await parse_one(text)
    assert candidate.amount == 31500
    assert candidate.amount_estimated is False
    assert candidate.memo is None
    assert candidate.pending_reason is None
    assert candidate.merchant == "ANTHROPIC CLAUDE SU"


async def test_custom_rate_from_config() -> None:
    config = SmsParseConfig(foreign_rates={"usd": 1400.5})
    candidate = await parse_one(OVERSEAS, config=config)
    assert candidate.amount == 30811  # 22 × 1,400.5
    assert candidate.memo == "USD 22.00 · 환율 추정 1,400.5원 · (US)"


async def test_currency_without_rate_is_a_parse_failure() -> None:
    text = (
        f"{OVERSEAS}\n\n[Web발신]\n신한체크해외승인 홍*동(1234) 11/16 09:00\n10.00 파운드 (GB)SHOP"
    )
    candidates, failures = await parse(text)
    assert [c.amount for c in candidates] == [31900]
    [failure] = failures
    assert failure["message_index"] == 2
    assert failure["reason"].startswith("[③금액]")
    assert "환율 설정이 없는 통화" in failure["reason"]
    assert "GBP" in failure["reason"]
    # 설정에 환율을 넣으면 읽힌다.
    added = SmsParseConfig(foreign_rates={**DEFAULT_FOREIGN_RATES, "GBP": 1800})
    candidates, failures = await parse(text, config=added)
    assert failures == []
    assert [c.amount for c in candidates] == [31900, 18000]


def test_foreign_rates_config() -> None:
    config = SmsParseConfig()
    assert config.foreign_rates == DEFAULT_FOREIGN_RATES == {"USD": 1450, "EUR": 1550, "JPY": 9.5}
    assert SmsParseConfig.model_fields["foreign_rates"].description == "외화 추정 환율(원)"
    assert SmsParseConfig(foreign_rates={" eur ": 1600}).foreign_rates == {"EUR": 1600}
    with pytest.raises(ValidationError):
        SmsParseConfig(foreign_rates={"USD": 0})
    assert get_block("sms_parse").parse_config({"foreign_rates": {"USD": 1300}}).foreign_rates == {
        "USD": 1300
    }


# --- 실패 단계명 -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "stage"),
    [
        ("알 수 없는 문자 12/31 23:58 12,000원 샘플상점", "[①카드사]"),
        ("신한카드 광고 12/31 23:58 12,000원 샘플상점", "[②상태]"),
        ("신한카드 승인 12/31 23:58 샘플상점", "[③금액]"),
        ("신한카드 승인 02/30 23:58 12,000원 샘플상점", "[④일시]"),
        ("신한카드 승인 12/31 23:58 12,000원", "[⑤가맹점]"),
    ],
)
async def test_failure_reason_names_the_stage(text: str, stage: str) -> None:
    candidates, failures = await parse(text, now=datetime(2027, 1, 1, tzinfo=UTC))
    assert candidates == []
    assert failures[0]["reason"].startswith(stage)


async def test_message_without_datetime_is_not_a_failure() -> None:
    candidate = await parse_one("신한카드 승인 12,000원 샘플상점")
    assert candidate.occurred_at == NOW
    assert candidate.occurred_at_estimated is True
    assert candidate.memo == "일시 추정(붙여넣은 시각)"


# --- CARD_SENDERS / CARD_EVENTS 키 -------------------------------------------------------


def test_card_tables_have_same_keys() -> None:
    assert CARD_SENDERS.keys() == CARD_EVENTS.keys()
    assert CARD_SENDERS.keys() == SENDER_PATTERNS.keys() == EVENT_PATTERNS.keys()
    assert "페이스페이" in CARD_SENDERS
    validate_card_tables(CARD_SENDERS, CARD_EVENTS)


def test_mismatched_card_tables_fail_at_once() -> None:
    with pytest.raises(ValueError, match="CARD_EVENTS에 없음: \\['새카드'\\]"):
        validate_card_tables({**CARD_SENDERS, "새카드": "새카드"}, CARD_EVENTS)
    with pytest.raises(ValueError, match="CARD_SENDERS에 없음: \\['옛카드'\\]"):
        validate_card_tables(CARD_SENDERS, {**CARD_EVENTS, "옛카드": "이용"})


def test_every_sender_key_can_be_used_without_key_error() -> None:
    # 발신 표기로 잡힌 모든 카드사가 문자 분리·파싱 단계에서 KeyError 없이 처리된다.
    for card in CARD_SENDERS:
        text = (
            f"[Web발신]\n{card} 승인 12/31 23:58 12,000원 샘플상점\n\n{card} 승인 12,000원 샘플상점"
        )
        assert len(list(messages(text))) == 2


def test_parsed_candidate_is_a_transaction_candidate() -> None:
    candidate = ParsedCandidate(
        occurred_at=NOW, amount=1, merchant="가", source=TransactionSource.SMS
    )
    assert candidate.occurred_at_estimated is False
    assert candidate.amount_estimated is False


async def test_confirm_applies_edited_time_and_amount_to_estimated_candidate(
    db: Session, user: User
) -> None:
    """서버 confirm이 사용자가 고친 일시·금액을 저장하고, 식별자(dedup_hash)는 유지하는지 확인."""
    [estimated] = (await parse(OVERSEAS))[0]
    agent = Agent(user_id=user.id, name="가계부")
    db.add(agent)
    db.flush()
    version = AgentVersion(agent_id=agent.id, version=1, config_json={})
    db.add(version)
    db.flush()
    db.add(
        AgentRun(
            agent_id=agent.id,
            version_id=version.id,
            trigger="manual_input",
            output_summary={DataKey.PENDING: [jsonable_encoder(estimated)]},
        )
    )
    db.flush()

    edited_at = datetime(2026, 11, 15, 10, 5, tzinfo=UTC)
    edited = estimated.model_copy(update={"amount": 31500, "occurred_at": edited_at})
    result = confirm_pending(
        db, user.id, [estimated.dedup_hash or ""], overrides={estimated.dedup_hash or "": edited}
    )
    [saved] = result.saved
    assert (saved.amount, saved.occurred_at.replace(tzinfo=UTC)) == (31500, edited_at)
    assert saved.dedup_hash == estimated.dedup_hash
