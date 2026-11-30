import base64
import io
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from PIL import Image

from app.blocks.ledger_ai.receipt_extract import (
    ReceiptExtractBlock,
    ReceiptExtractConfig,
    ReceiptExtraction,
    ReceiptItem,
)
from app.blocks.ledger_ai.receipt_image import InvalidReceiptImage
from app.engine.block import RunContext, get_block
from app.llm import LLMUnavailable
from app.models import TransactionSource
from app.schemas.data import DataKey, InputFile, TransactionCandidate
from tests.ledger_ai.conftest import NOW, FakeLLM


def jpeg_file(size: tuple[int, int] = (50, 50)) -> InputFile:
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, format="JPEG")
    return InputFile(filename="r.jpg", content_type="image/jpeg", content=buffer.getvalue())


def extraction(**overrides: Any) -> ReceiptExtraction:
    values: dict[str, Any] = {
        "occurred_at": "2026-11-30T18:42:10",
        "merchant": "스타벅스 강남점",
        "total": 10300,
        "payment_method": "신한카드",
        "items": [
            ReceiptItem(name="아메리카노", price=4500, quantity=2),
            ReceiptItem(name="케이크"),
        ],
        "confidence": 0.93,
    }
    values.update(overrides)
    return ReceiptExtraction(**values)


async def run_block(ctx: RunContext, data: dict[str, Any], **config: Any) -> dict[str, Any]:
    block = get_block("receipt_extract")
    return await block.run(ctx, data, block.parse_config(config))


async def test_extracts_candidate_with_vision_llm(make_ctx: Callable[..., RunContext]) -> None:
    llm = FakeLLM(lambda _: extraction())
    out = await run_block(make_ctx(llm), {DataKey.RECEIPT_IMAGE: jpeg_file()})

    (candidate,) = out[DataKey.TRANSACTIONS]
    assert isinstance(candidate, TransactionCandidate)
    assert candidate.merchant == "스타벅스 강남점"
    assert candidate.amount == 10300
    assert candidate.payment_method == "신한카드"
    assert candidate.source == TransactionSource.RECEIPT
    assert candidate.confidence == 0.93
    assert candidate.pending_reason is None
    assert candidate.memo == "아메리카노 x2, 케이크"
    # 한국 시간 18:42 → UTC 09:42
    assert candidate.occurred_at == datetime(2026, 11, 30, 9, 42, 10, tzinfo=UTC)


async def test_calls_llm_once_via_ctx_with_vision_tier_and_schema(
    make_ctx: Callable[..., RunContext],
) -> None:
    llm = FakeLLM(lambda _: extraction())
    await run_block(make_ctx(llm), {DataKey.RECEIPT_IMAGE: jpeg_file()})

    (call,) = llm.calls
    assert call["block"] == "receipt_extract"
    assert call["tier"] == "vision"
    assert call["schema"] is ReceiptExtraction
    system, user = call["messages"]
    assert system["role"] == "system"
    parts = user["content"]
    assert "2026-12-01" in parts[0]["text"]  # 연도 추정용 오늘 날짜(한국 시간)
    image = parts[1]
    assert image["type"] == "image" and image["media_type"] == "image/jpeg"
    assert base64.b64decode(image["data"]).startswith(b"\xff\xd8\xff")


async def test_sends_resized_image_to_llm(make_ctx: Callable[..., RunContext]) -> None:
    llm = FakeLLM(lambda _: extraction())
    await run_block(make_ctx(llm), {DataKey.RECEIPT_IMAGE: jpeg_file((4000, 2000))})
    sent = base64.b64decode(llm.calls[0]["messages"][1]["content"][1]["data"])
    assert Image.open(io.BytesIO(sent)).size == (1600, 800)


async def test_without_receipt_image_returns_empty_and_skips_llm(
    make_ctx: Callable[..., RunContext],
) -> None:
    llm = FakeLLM(lambda _: extraction())
    assert await run_block(make_ctx(llm), {DataKey.TRANSACTIONS: []}) == {}
    assert llm.calls == []


async def test_appends_to_existing_transactions(make_ctx: Callable[..., RunContext]) -> None:
    earlier = TransactionCandidate(
        occurred_at=NOW, amount=1000, merchant="CU", source=TransactionSource.SMS
    )
    out = await run_block(
        make_ctx(FakeLLM(lambda _: extraction())),
        {DataKey.RECEIPT_IMAGE: jpeg_file(), DataKey.TRANSACTIONS: [earlier]},
    )
    assert [c.merchant for c in out[DataKey.TRANSACTIONS]] == ["CU", "스타벅스 강남점"]


async def test_accepts_dict_input_file(make_ctx: Callable[..., RunContext]) -> None:
    out = await run_block(
        make_ctx(FakeLLM(lambda _: extraction())),
        {DataKey.RECEIPT_IMAGE: jpeg_file().model_dump()},
    )
    assert len(out[DataKey.TRANSACTIONS]) == 1


async def test_llm_unavailable_propagates(make_ctx: Callable[..., RunContext]) -> None:
    with pytest.raises(LLMUnavailable):
        await run_block(make_ctx(FakeLLM()), {DataKey.RECEIPT_IMAGE: jpeg_file()})


async def test_invalid_image_fails_before_calling_llm(
    make_ctx: Callable[..., RunContext],
) -> None:
    llm = FakeLLM(lambda _: extraction())
    bad = InputFile(filename="x.pdf", content_type="application/pdf", content=b"%PDF-1.4")
    with pytest.raises(InvalidReceiptImage):
        await run_block(make_ctx(llm), {DataKey.RECEIPT_IMAGE: bad})
    assert llm.calls == []


async def test_unreadable_values_become_pending_reasons(
    make_ctx: Callable[..., RunContext],
) -> None:
    blurry = extraction(occurred_at=None, merchant=None, total=None, confidence=0.9)
    out = await run_block(make_ctx(FakeLLM(lambda _: blurry)), {DataKey.RECEIPT_IMAGE: jpeg_file()})

    (candidate,) = out[DataKey.TRANSACTIONS]
    assert candidate.amount == 0
    assert candidate.merchant == ""
    assert candidate.occurred_at == NOW  # 모르면 실행 시각, 추측으로 채우지 않는다
    assert candidate.confidence == 0.5  # 읽지 못한 값이 있으면 상한
    for reason in ("날짜를 읽지 못했어요", "가맹점을 읽지 못했어요", "금액을 읽지 못했어요"):
        assert reason in (candidate.pending_reason or "")


async def test_date_only_uses_noon_seoul(make_ctx: Callable[..., RunContext]) -> None:
    out = await run_block(
        make_ctx(FakeLLM(lambda _: extraction(occurred_at="2026-11-28"))),
        {DataKey.RECEIPT_IMAGE: jpeg_file()},
    )
    assert out[DataKey.TRANSACTIONS][0].occurred_at == datetime(2026, 11, 28, 3, 0, tzinfo=UTC)


async def test_explicit_timezone_is_respected(make_ctx: Callable[..., RunContext]) -> None:
    out = await run_block(
        make_ctx(FakeLLM(lambda _: extraction(occurred_at="2026-11-30T09:00:00+00:00"))),
        {DataKey.RECEIPT_IMAGE: jpeg_file()},
    )
    assert out[DataKey.TRANSACTIONS][0].occurred_at == datetime(2026, 11, 30, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize("raw", ["어제", "2026-13-45", "  "])
async def test_unparseable_date_is_pending(make_ctx: Callable[..., RunContext], raw: str) -> None:
    out = await run_block(
        make_ctx(FakeLLM(lambda _: extraction(occurred_at=raw))),
        {DataKey.RECEIPT_IMAGE: jpeg_file()},
    )
    assert "날짜를 읽지 못했어요" in out[DataKey.TRANSACTIONS][0].pending_reason


async def test_far_future_date_is_pending(make_ctx: Callable[..., RunContext]) -> None:
    out = await run_block(
        make_ctx(FakeLLM(lambda _: extraction(occurred_at="2027-11-30T10:00:00"))),
        {DataKey.RECEIPT_IMAGE: jpeg_file()},
    )
    candidate = out[DataKey.TRANSACTIONS][0]
    assert candidate.pending_reason == "날짜가 미래로 읽혔어요"
    assert candidate.occurred_at == NOW


async def test_refund_receipt_keeps_negative_amount(make_ctx: Callable[..., RunContext]) -> None:
    out = await run_block(
        make_ctx(FakeLLM(lambda _: extraction(total=-8000))),
        {DataKey.RECEIPT_IMAGE: jpeg_file()},
    )
    assert out[DataKey.TRANSACTIONS][0].amount == -8000


async def test_default_payment_method_fills_only_when_missing(
    make_ctx: Callable[..., RunContext],
) -> None:
    ctx = make_ctx(FakeLLM(lambda _: extraction(payment_method=None)))
    out = await run_block(ctx, {DataKey.RECEIPT_IMAGE: jpeg_file()}, default_payment_method="현금")
    assert out[DataKey.TRANSACTIONS][0].payment_method == "현금"

    ctx = make_ctx(FakeLLM(lambda _: extraction(payment_method="신한카드")))
    out = await run_block(ctx, {DataKey.RECEIPT_IMAGE: jpeg_file()}, default_payment_method="현금")
    assert out[DataKey.TRANSACTIONS][0].payment_method == "신한카드"


async def test_confidence_is_clamped_to_unit_range(make_ctx: Callable[..., RunContext]) -> None:
    out = await run_block(
        make_ctx(FakeLLM(lambda _: extraction(confidence=7.0))),
        {DataKey.RECEIPT_IMAGE: jpeg_file()},
    )
    assert out[DataKey.TRANSACTIONS][0].confidence == 1.0


async def test_many_items_are_summarized_in_memo(make_ctx: Callable[..., RunContext]) -> None:
    items = [ReceiptItem(name=f"품목{i}") for i in range(15)]
    out = await run_block(
        make_ctx(FakeLLM(lambda _: extraction(items=items))),
        {DataKey.RECEIPT_IMAGE: jpeg_file()},
    )
    memo = out[DataKey.TRANSACTIONS][0].memo
    assert memo.startswith("품목0, 품목1") and memo.endswith("외 5개")


def test_block_contract() -> None:
    block = ReceiptExtractBlock()
    assert block.input_keys == (DataKey.RECEIPT_IMAGE, DataKey.TRANSACTIONS)
    assert block.output_keys == (DataKey.TRANSACTIONS,)
    assert ReceiptExtractConfig().default_payment_method is None
    with pytest.raises(ValueError):
        block.parse_config({"unknown": 1})
