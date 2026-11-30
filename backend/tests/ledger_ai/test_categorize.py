from collections.abc import Callable
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.blocks.ledger_ai.categorize import (
    CategorizeBlock,
    CategoryAssignment,
    CategoryBatch,
)
from app.blocks.ledger_ai.keywords import DEFAULT_CATEGORIES, DEFAULT_KEYWORDS
from app.blocks.ledger_ai.matching import KeywordMatcher
from app.engine.block import RunContext, get_block
from app.models import CategoryRule, TransactionSource, User
from app.schemas.data import DataKey, TransactionCandidate
from tests.ledger_ai.conftest import NOW, FakeLLM


def tx(merchant: str, category: str | None = None) -> TransactionCandidate:
    return TransactionCandidate(
        occurred_at=NOW,
        amount=5000,
        merchant=merchant,
        category=category,
        source=TransactionSource.SMS,
    )


def answering(mapping: dict[str, str]) -> FakeLLM:
    """요청의 가맹점 이름→카테고리 매핑으로 응답하는 가짜 LLM."""
    import json

    def respond(messages: list[Any]) -> BaseModel:
        payload = json.loads(messages[1]["content"])
        return CategoryBatch(
            assignments=[
                CategoryAssignment(index=m["index"], category=mapping.get(m["name"], "기타"))
                for m in payload["merchants"]
            ]
        )

    return FakeLLM(respond)


async def categorize(ctx: RunContext, merchants: list[Any], **config: Any) -> list[str | None]:
    block = get_block("categorize")
    items = [tx(m) if isinstance(m, str) else m for m in merchants]
    out = await block.run(ctx, {DataKey.TRANSACTIONS: items}, block.parse_config(config))
    return [c.category for c in out[DataKey.TRANSACTIONS]]


def test_default_dictionary_has_at_least_50_unique_keywords() -> None:
    keywords = [keyword for keyword, _ in DEFAULT_KEYWORDS]
    assert len(set(keywords)) >= 50
    assert len(keywords) == len(set(keywords))  # 같은 키워드가 두 카테고리에 들어가면 안 된다
    assert {category for _, category in DEFAULT_KEYWORDS} <= set(DEFAULT_CATEGORIES)


@pytest.mark.parametrize(
    ("merchant", "expected"),
    [
        ("스타벅스 강남역점", "카페"),
        ("카카오T택시", "교통"),
        ("쿠팡(주)", "쇼핑"),
        ("쿠팡이츠", "식비"),  # 더 긴 키워드가 이긴다
        ("쿠팡와우멤버십", "구독"),
        ("넷플릭스", "구독"),
        ("NETFLIX.COM".replace("NETFLIX.COM", "넷플릭스코리아"), "구독"),
        ("CU 역삼점", "생활"),
        ("이마트24 서초점", "생활"),
        ("이마트 성수점", "식비"),
        ("GS25역삼", "생활"),
        ("메가박스 코엑스", "문화"),
        ("서울정형외과의원", "의료"),
        ("해커스어학원", "교육"),
        ("S-OIL 셀프주유소", "교통"),
        ("스타 벅스", "카페"),  # 공백 무시
        ("맥도날드", "식비"),
    ],
)
def test_default_dictionary_matches(merchant: str, expected: str) -> None:
    matcher = KeywordMatcher(DEFAULT_KEYWORDS)
    assert matcher.match(merchant) == expected


@pytest.mark.parametrize("merchant", ["ACUVUE 렌즈", "BCUBE", "알수없는상점", ""])
def test_default_dictionary_ignores_unrelated(merchant: str) -> None:
    assert KeywordMatcher(DEFAULT_KEYWORDS).match(merchant) is None


async def test_dictionary_only_needs_no_llm(make_ctx: Callable[..., RunContext]) -> None:
    llm = FakeLLM()
    result = await categorize(make_ctx(llm), ["스타벅스", "카카오T", "쿠팡", "넷플릭스"])
    assert result == ["카페", "교통", "쇼핑", "구독"]
    assert llm.calls == []


async def test_user_rule_beats_default_dictionary(
    db: Session, user: User, make_ctx: Callable[..., RunContext]
) -> None:
    db.add(CategoryRule(user_id=user.id, keyword="스타벅스", category="식비"))
    db.flush()
    assert await categorize(make_ctx(), ["스타벅스 강남점"]) == ["식비"]


async def test_other_users_rules_are_ignored(
    db: Session, other_user: User, make_ctx: Callable[..., RunContext]
) -> None:
    db.add(CategoryRule(user_id=other_user.id, keyword="스타벅스", category="식비"))
    db.flush()
    assert await categorize(make_ctx(), ["스타벅스"]) == ["카페"]


async def test_newer_rule_wins_on_same_length_keyword(
    db: Session, user: User, make_ctx: Callable[..., RunContext]
) -> None:
    db.add_all(
        [
            CategoryRule(user_id=user.id, keyword="동네상점", category="식비"),
            CategoryRule(user_id=user.id, keyword="동네상회", category="생활"),
        ]
    )
    db.flush()
    assert await categorize(make_ctx(), ["동네상점 본점", "동네상회"]) == ["식비", "생활"]


async def test_custom_rule_can_use_category_outside_config_list(
    db: Session, user: User, make_ctx: Callable[..., RunContext]
) -> None:
    db.add(CategoryRule(user_id=user.id, keyword="헬스장", category="운동"))
    db.flush()
    assert await categorize(make_ctx(), ["24시 헬스장"]) == ["운동"]


async def test_unknown_merchants_go_to_llm_in_one_call(
    make_ctx: Callable[..., RunContext],
) -> None:
    llm = answering({"홍길동상점": "식비", "아무개문구": "쇼핑"})
    result = await categorize(
        make_ctx(llm), ["스타벅스", "홍길동상점", "아무개문구", "홍길동상점", "넷플릭스"]
    )
    assert result == ["카페", "식비", "쇼핑", "식비", "구독"]
    (call,) = llm.calls  # 묶어서 1회
    assert call["tier"] == "small"
    assert call["block"] == "categorize"
    assert call["schema"] is CategoryBatch
    sent = call["messages"][1]["content"]
    assert "홍길동상점" in sent and "아무개문구" in sent
    assert "스타벅스" not in sent  # 규칙·사전으로 정한 건 보내지 않는다
    assert sent.count("홍길동상점") == 1  # 같은 가맹점은 한 번만


async def test_llm_unavailable_falls_back_to_etc_without_failing(
    make_ctx: Callable[..., RunContext],
) -> None:
    result = await categorize(make_ctx(FakeLLM()), ["스타벅스", "홍길동상점"])
    assert result == ["카페", "기타"]


async def test_use_llm_false_never_calls_llm(make_ctx: Callable[..., RunContext]) -> None:
    llm = answering({"홍길동상점": "식비"})
    result = await categorize(make_ctx(llm), ["홍길동상점", "스타벅스"], use_llm=False)
    assert result == ["기타", "카페"]
    assert llm.calls == []


async def test_llm_answer_outside_category_list_becomes_etc(
    make_ctx: Callable[..., RunContext],
) -> None:
    llm = answering({"홍길동상점": "외식", "아무개문구": "쇼핑"})
    assert await categorize(make_ctx(llm), ["홍길동상점", "아무개문구"]) == ["기타", "쇼핑"]


async def test_llm_bad_index_and_missing_items_become_etc(
    make_ctx: Callable[..., RunContext],
) -> None:
    llm = FakeLLM(
        lambda _: CategoryBatch(
            assignments=[
                CategoryAssignment(index=99, category="식비"),
                CategoryAssignment(index=0, category="식비"),
            ]
        )
    )
    assert await categorize(make_ctx(llm), ["가게A", "가게B"]) == ["식비", "기타"]


async def test_dictionary_category_not_in_config_falls_through_to_llm(
    make_ctx: Callable[..., RunContext],
) -> None:
    llm = answering({"스타벅스": "식비"})
    result = await categorize(make_ctx(llm), ["스타벅스"], categories=["식비", "교통"])
    assert result == ["식비"]
    assert llm.calls[0]["messages"][1]["content"].count("식비") >= 1


async def test_existing_category_is_kept(make_ctx: Callable[..., RunContext]) -> None:
    llm = FakeLLM()
    result = await categorize(make_ctx(llm), [tx("스타벅스", "회식"), "스타벅스"])
    assert result == ["회식", "카페"]


async def test_empty_input(make_ctx: Callable[..., RunContext]) -> None:
    block = get_block("categorize")
    out = await block.run(make_ctx(), {DataKey.TRANSACTIONS: []}, block.parse_config({}))
    assert out == {DataKey.TRANSACTIONS: []}


async def test_does_not_mutate_input_candidates(make_ctx: Callable[..., RunContext]) -> None:
    original = tx("스타벅스")
    block = get_block("categorize")
    await block.run(make_ctx(), {DataKey.TRANSACTIONS: [original]}, block.parse_config({}))
    assert original.category is None


def test_config_validation() -> None:
    block = CategorizeBlock()
    config = block.parse_config({"categories": [" 식비 ", "식비", "", "교통"]})
    assert config.categories == ["식비", "교통"]
    assert block.parse_config({}).categories == list(DEFAULT_CATEGORIES)
    assert block.parse_config({}).use_llm is True
    for bad in ({"categories": []}, {"categories": ["  "]}, {"categories": ["x" * 51]}, {"x": 1}):
        with pytest.raises(ValueError):
            block.parse_config(bad)
