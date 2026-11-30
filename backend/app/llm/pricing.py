"""LLM 단가표(pricing.toml) 로딩과 원화 비용 계산. 금액 계산은 Decimal → 원 단위 정수."""

import tomllib
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import cache
from pathlib import Path
from typing import Any

PRICING_FILE = Path(__file__).with_name("pricing.toml")
_MTOK = Decimal(1_000_000)


@dataclass(frozen=True)
class ModelPrice:
    input_usd_per_mtok: Decimal
    output_usd_per_mtok: Decimal


@dataclass(frozen=True)
class PriceTable:
    usd_krw: Decimal
    models: dict[str, ModelPrice]

    def find(self, model: str) -> ModelPrice | None:
        """정확히 같은 이름, 없으면 '<이름>-'로 시작하는 가장 긴 키(날짜 접미사 대응)."""
        if model in self.models:
            return self.models[model]
        candidates = [key for key in self.models if model.startswith(f"{key}-")]
        if not candidates:
            return None
        return self.models[max(candidates, key=len)]

    def cost_krw(self, model: str, input_tokens: int, output_tokens: int) -> int | None:
        """원 단위 정수 비용(반올림). 표에 없는 모델이면 None."""
        price = self.find(model)
        if price is None:
            return None
        usd = (
            Decimal(input_tokens) * price.input_usd_per_mtok
            + Decimal(output_tokens) * price.output_usd_per_mtok
        ) / _MTOK
        return int((usd * self.usd_krw).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def parse_price_table(text: str) -> PriceTable:
    raw: dict[str, Any] = tomllib.loads(text, parse_float=Decimal)
    models = {
        name: ModelPrice(
            input_usd_per_mtok=Decimal(entry["input"]),
            output_usd_per_mtok=Decimal(entry["output"]),
        )
        for name, entry in raw.get("models", {}).items()
    }
    return PriceTable(usd_krw=Decimal(raw["usd_krw"]), models=models)


@cache
def load_price_table(path: Path = PRICING_FILE) -> PriceTable:
    return parse_price_table(path.read_text("utf-8"))
