"""LLM 단가표(pricing.toml) 로딩과 원화 비용 계산. 금액 계산은 Decimal → 원 단위 정수.

입력 토큰은 세 가지 단가로 나눠 계산한다: 일반 입력, 캐시 쓰기(cache_write), 캐시 읽기(cache_read).
표에 캐시 단가가 없으면 쓰기는 입력 단가의 1.25배, 읽기는 입력 단가 그대로(덜 세지 않게) 본다.
"""

import tomllib
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import cache
from pathlib import Path
from typing import Any

PRICING_FILE = Path(__file__).with_name("pricing.toml")
_MTOK = Decimal(1_000_000)
# 표에 캐시 쓰기 단가가 없을 때 입력 단가에 곱하는 배수(Anthropic 5분 TTL 기준).
DEFAULT_CACHE_WRITE_MULTIPLIER = Decimal("1.25")


@dataclass(frozen=True)
class ModelPrice:
    input_usd_per_mtok: Decimal
    output_usd_per_mtok: Decimal
    cache_write_usd_per_mtok: Decimal | None = None
    cache_read_usd_per_mtok: Decimal | None = None

    @property
    def cache_write(self) -> Decimal:
        if self.cache_write_usd_per_mtok is not None:
            return self.cache_write_usd_per_mtok
        return self.input_usd_per_mtok * DEFAULT_CACHE_WRITE_MULTIPLIER

    @property
    def cache_read(self) -> Decimal:
        if self.cache_read_usd_per_mtok is not None:
            return self.cache_read_usd_per_mtok
        return self.input_usd_per_mtok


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

    def cost_krw(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        *,
        cache_creation_tokens: int = 0,
        cache_read_tokens: int = 0,
    ) -> int | None:
        """원 단위 정수 비용(반올림). 표에 없는 모델이면 None.

        input_tokens는 전체 입력이다. 그중 cache_creation_tokens·cache_read_tokens는 캐시 단가로,
        나머지는 일반 입력 단가로 계산한다.
        """
        price = self.find(model)
        if price is None:
            return None
        uncached = max(0, input_tokens - cache_creation_tokens - cache_read_tokens)
        usd = (
            Decimal(uncached) * price.input_usd_per_mtok
            + Decimal(cache_creation_tokens) * price.cache_write
            + Decimal(cache_read_tokens) * price.cache_read
            + Decimal(output_tokens) * price.output_usd_per_mtok
        ) / _MTOK
        return int((usd * self.usd_krw).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _optional(value: Any) -> Decimal | None:
    return None if value is None else Decimal(value)


def parse_price_table(text: str) -> PriceTable:
    raw: dict[str, Any] = tomllib.loads(text, parse_float=Decimal)
    models = {
        name: ModelPrice(
            input_usd_per_mtok=Decimal(entry["input"]),
            output_usd_per_mtok=Decimal(entry["output"]),
            cache_write_usd_per_mtok=_optional(entry.get("cache_write")),
            cache_read_usd_per_mtok=_optional(entry.get("cache_read")),
        )
        for name, entry in raw.get("models", {}).items()
    }
    return PriceTable(usd_krw=Decimal(raw["usd_krw"]), models=models)


@cache
def load_price_table(path: Path = PRICING_FILE) -> PriceTable:
    return parse_price_table(path.read_text("utf-8"))
