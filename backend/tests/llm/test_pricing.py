"""단가표(pricing.toml)와 원화 비용 계산."""

import pytest

from app.llm.pricing import load_price_table, parse_price_table
from app.llm.settings import DEFAULT_MODELS

TABLE = parse_price_table(
    """
usd_krw = 1000
[models."m"]
input = 1.0
output = 0
[models."gpt-5.4"]
input = 2.0
output = 0
[models."gpt-5.4-mini"]
input = 0.5
output = 0
"""
)


@pytest.mark.parametrize(
    ("tokens", "expected"),
    [(1500, 2), (1400, 1), (500, 1), (499, 0), (0, 0)],  # 원 단위 반올림(ROUND_HALF_UP)
)
def test_cost_is_rounded_integer_won(tokens: int, expected: int) -> None:
    cost = TABLE.cost_krw("m", tokens, 0)
    assert cost == expected
    assert isinstance(cost, int)


def test_dated_model_name_uses_longest_prefix() -> None:
    assert TABLE.cost_krw("gpt-5.4-2026-03-05", 1_000_000, 0) == 2000
    assert TABLE.cost_krw("gpt-5.4-mini-2026-03-05", 1_000_000, 0) == 500
    assert TABLE.cost_krw("gpt-5.40", 1_000_000, 0) is None
    assert TABLE.cost_krw("unknown", 1, 1) is None


def test_bundled_table_prices_every_default_model() -> None:
    table = load_price_table()
    for provider, tiers in DEFAULT_MODELS.items():
        for tier, model in tiers.items():
            assert table.find(model) is not None, (provider, tier, model)


def test_bundled_table_example() -> None:
    # claude-opus-5-5: 입력 $4, 출력 $20 / 1M. (1000×4 + 500×20)/1e6 × 1450 = 20.3 → 20원
    assert load_price_table().cost_krw("claude-opus-5-5", 1000, 500) == 20


CACHE_TABLE = parse_price_table(
    """
usd_krw = 1000
[models."cached"]
input = 2.0
output = 10.0
cache_write = 2.5
cache_read = 0.1
[models."plain"]
input = 2.0
output = 0
"""
)


def test_cache_tokens_use_cache_prices() -> None:
    # 일반 입력 1M×2 + 캐시 쓰기 1M×2.5 + 캐시 읽기 10M×0.1 + 출력 0.1M×10 = 6.5 USD
    cost = CACHE_TABLE.cost_krw(
        "cached",
        12_000_000,
        100_000,
        cache_creation_tokens=1_000_000,
        cache_read_tokens=10_000_000,
    )
    assert cost == 6500
    # 캐시 토큰이 없으면 이전 계산과 같다.
    assert CACHE_TABLE.cost_krw("cached", 1_000_000, 0) == 2000


def test_missing_cache_prices_never_undercount() -> None:
    # 캐시 단가가 없으면 쓰기는 입력의 1.25배, 읽기는 입력 단가 그대로.
    assert CACHE_TABLE.cost_krw("plain", 1_000_000, 0, cache_creation_tokens=1_000_000) == 2500
    assert CACHE_TABLE.cost_krw("plain", 1_000_000, 0, cache_read_tokens=1_000_000) == 2000


def test_bundled_table_has_cache_prices_for_anthropic_defaults() -> None:
    table = load_price_table()
    for model in DEFAULT_MODELS["anthropic"].values():
        price = table.find(model)
        assert price is not None
        assert price.cache_write_usd_per_mtok is not None, model
        assert price.cache_read_usd_per_mtok is not None, model
        assert price.cache_read_usd_per_mtok < price.input_usd_per_mtok
    sonnet = table.find("claude-sonnet-5-5")
    assert sonnet is not None and sonnet.cache_read_usd_per_mtok is not None
