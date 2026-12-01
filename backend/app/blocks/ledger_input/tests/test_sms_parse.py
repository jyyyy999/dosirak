from datetime import UTC, datetime
from hashlib import sha256

import pytest
from sqlalchemy.orm import Session

from app.blocks import load_blocks
from app.blocks.ledger_input.sms_parse import PARSE_FAILURES, SmsParseBlock, SmsParseConfig
from app.engine.block import RunContext, get_block, merge_step_output
from app.models import TransactionSource
from app.schemas.data import DataKey, TransactionCandidate

NOW = datetime(2027, 1, 1, 0, 0, tzinfo=UTC)
DATE = datetime(2026, 12, 31, 14, 58, tzinfo=UTC)

# 추측 포맷: 카드사별 실물 원문을 대조하지 않은 합성 샘플이다.
# 각 카드사에 승인(할부)/취소/해외/실패 샘플을 제공한다.
# 실패 샘플은 일시 없음(추정 처리)·외화 전용(환율 추정)이 아닌, 실제로 읽을 수 없는 문자여야 한다.
CARDS = [
    (
        "신한카드",
        "신한카드(****)승인 가*명님 12/31 23:58 12,000원 3개월 샘플상점 누적 900,000원",
        "신한 **** 승인취소 12,000원 12/31 23:58 샘플상점",
        "신한카드 해외승인 12/31 23:58 USD 8.40 (11,200원) 샘플상점",
        "신한카드 승인 12/31 23:58 샘플상점 누적 900,000원",
    ),
    (
        "KB국민카드",
        "KB국민카드 승인\n가*명님\n12,000원 할부 3개월\n12/31 23:58\n샘플상점",
        "KB국민(****)취소 12/31 23:58 샘플상점 12,000원",
        "국민카드 해외승인\n12/31 23:58\n8.40 USD\n원화금액: 11,200원\n샘플상점",
        "KB국민카드 승인거절 12/31 23:58 12,000원 샘플상점",
    ),
    (
        "삼성카드",
        "삼성카드 승인\n가*명\n12/31 23:58\n12,000원 3개월\n가맹점: 샘플상점",
        "삼성카드 매입취소 12/31 23:58 -12,000원 샘플상점",
        "삼성카드 해외 승인 JPY 1200 / 11,200원 12/31 23:58 샘플상점",
        "삼성카드 승인 12/31 29:58 12,000원 샘플상점",
    ),
    (
        "현대카드",
        "[현대카드]승인\n12/31 23:58 / 샘플상점 / 12,000원 / 3개월",
        "현대카드 이용취소 12,000원\n샘플상점\n12/31 23:58",
        "현대카드 해외이용 12/31 23:58 8.40달러 (KRW 11,200) 샘플상점",
        "현대카드 12/31 23:58 12,000원 샘플상점",
    ),
    (
        "롯데카드",
        "롯데카드(****) 승인\n샘플상점\n12/31 23:58\n12,000원 할부 3개월",
        "롯데카드 결제 취소 12/31 23:58 샘플상점 12,000원",
        "롯데카드 해외승인 €8.40 (₩11,200) / 12/31 23:58 / 샘플상점",
        "롯데카드 광고 12/31 23:58 샘플상점",
    ),
    (
        "우리카드",
        "우리카드 승인 12/31 23:58 12,000원(3개월) 샘플상점",
        "우리카드 부분취소\n12/31 23:58\n12,000원\n샘플상점",
        "우리카드 해외사용 8.40USD / 11,200 KRW / 12/31 23:58 / 샘플상점",
        "우리카드 승인 02/30 23:58 12,000원 샘플상점",
    ),
    (
        "하나카드",
        "하나카드\n(****)\n승인\n12/31 23:58\n12,000원\n3개월\n샘플상점",
        "하나카드 승인취소\n가*명님\n12/31 23:58\n12,000원\n샘플상점",
        "하나카드 해외승인 USD 8.40\n12/31 23:58\n원화환산금액 11,200원\n샘플상점",
        "하나카드 승인 12/31 23:58 12,000원",
    ),
    (
        "NH농협카드",
        "NH 농협 카드 승인 12/31 23:58 12,000원 3개월 샘플상점",
        "NH농협카드 취소 12/31 23:58 12,000원 샘플상점",
        "농협카드 해외 승인\n12/31 23:58 USD 8.40\n11,200원\n샘플상점",
        "NH카드 해외승인 12/31 23:58 샘플상점 누적 900,000원",
    ),
    (
        "BC카드",
        "BC카드 사용 12,000원 3개월\n12/31 23:58\n샘플상점",
        "비씨카드 매입취소 12/31 23:58 12,000원 샘플상점",
        "BC카드 해외이용 12/31 23:58 USD 8.40\n가맹점 샘플상점\nKRW 11,200",
        "BC카드 승인 12/31 23:58 샘플상점",
    ),
    (
        "카카오뱅크",
        "카카오뱅크 체크카드 사용\n12/31 23:58 12,000원 3개월\n샘플상점\n잔액 99,000원",
        "카뱅 체크카드 사용취소 12/31 23:58 12,000원 샘플상점",
        "카카오뱅크 해외 사용\n12/31 23:58 USD 8.40 (11,200원) 샘플상점",
        "카카오뱅크 체크카드 사용 12/31 23:58 12,00원 샘플상점",
    ),
    (
        "토스뱅크",
        "토스뱅크 체크카드 결제 12/31 23:58 12,000원 3개월 샘플상점",
        "토스뱅크 결제취소 12/31 23:58 12,000원 샘플상점",
        "토스뱅크 해외결제 USD 8.40 / 11,200원 / 12/31 23:58 / 샘플상점",
        "토스뱅크 체크카드 결제 예정 12/31 23:58 12,000원 샘플상점",
    ),
]


@pytest.mark.parametrize(
    ("card", "approval", "cancellation", "foreign", "failure"),
    CARDS,
    ids=[entry[0] for entry in CARDS],
)
async def test_card_samples(
    card: str, approval: str, cancellation: str, foreign: str, failure: str
) -> None:
    with Session() as db:
        ctx = RunContext(1, db, None, NOW)
        text = "\n".join(f"[Web발신]\n{sms}" for sms in (approval, cancellation, foreign, failure))
        output = await SmsParseBlock().run(ctx, {DataKey.SMS_TEXT: text}, SmsParseConfig())
    candidates = output[DataKey.TRANSACTIONS]
    assert [item.amount for item in candidates] == [12000, -12000, 11200]
    assert [item.memo for item in candidates] == ["할부 3개월", None, None]
    assert all(item.payment_method == card for item in candidates)
    assert all(item.occurred_at == DATE for item in candidates)
    assert all(item.merchant == "샘플상점" for item in candidates)
    assert all(item.source is TransactionSource.SMS for item in candidates)
    assert len(output[PARSE_FAILURES]) == 1
    assert output[PARSE_FAILURES][0]["message_index"] == 4
    assert output[PARSE_FAILURES][0]["reason"]


async def test_registered_block_appends_and_hashes_normalized_values() -> None:
    load_blocks()
    block = get_block("sms_parse")
    old = TransactionCandidate(
        occurred_at=NOW, amount=1, merchant="이전 거래", source=TransactionSource.MANUAL
    )
    data = {
        DataKey.TRANSACTIONS: [old],
        DataKey.SMS_TEXT: (
            "신한카드 승인 2026/12/31 23:58:42 일시불 20,000원 ＡＢ Ｃ 가게\n"
            "KB국민 승인 2026-12-31 23:58:05 20,000원 abc가게\n\n"
            "인증 안내\n\n\n"
            "알 수 없는 문자"
        ),
    }
    config = block.parse_config(
        {"ignore_keywords": ["인증", " "], "default_payment_method": "업무용"}
    )
    with Session() as db:
        ctx = RunContext(1, db, None, NOW)
        output = await block.run(ctx, data, config)
        assert await block.run(ctx, {}, config) == {}
    merged = merge_step_output(block, data, output)
    previous, first, second = merged[DataKey.TRANSACTIONS]
    assert previous is old
    assert data[DataKey.TRANSACTIONS] == [old]
    assert first.payment_method == second.payment_method == "업무용"
    assert first.memo == "일시불"
    expected = sha256(b"2026-12-31T14:58+00:00|20000|" + "abc가게".encode()).hexdigest()
    assert first.dedup_hash == second.dedup_hash == expected
    assert output[PARSE_FAILURES] == [
        {"message_index": 4, "reason": "[①카드사] 지원하는 카드사를 찾을 수 없습니다."}
    ]


async def test_prefers_labeled_krw_and_local_leap_date() -> None:
    text = "현대카드 해외승인 02/29 17:05 USD 2.40\n수수료 100원\n원화환산금액 3,450원\n샘플상점"
    with Session() as db:
        ctx = RunContext(1, db, None, NOW)
        output = await SmsParseBlock().run(ctx, {DataKey.SMS_TEXT: text}, SmsParseConfig())
    candidate = output[DataKey.TRANSACTIONS][0]
    assert candidate.occurred_at == datetime(2024, 2, 29, 8, 5, tzinfo=UTC)
    assert candidate.amount == 3450
    assert candidate.merchant == "샘플상점"
