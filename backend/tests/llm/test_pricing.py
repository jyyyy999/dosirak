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
