"""조건 재료. 기록 값 비교(ViewFilter)와 다른 기록 참조(exists_in·not_exists_in)를 함께 쓴다.

다른 기록 참조는 반찬끼리 연결하는 규칙이다. 예: "알바 근무 기록이 같은 날 있으면".
- collection: 찾을 냉장고 key. 이 반찬에 같은 key가 있으면 그것만, 없으면 내 다른 반찬
  (켜져 있는 것)의 같은 key 냉장고를 모두 본다.
- rules: 상대 기록에 적용할 값 비교 조건(AND). 비우면 기록이 있기만 하면 된다.
- same_day: 참이면 기준 날짜(Asia/Seoul)와 같은 날의 기록만 본다. 기준 날짜는 date_field 값,
  없으면 호출하는 쪽이 주는 기준 시각(조건 재료는 기록 시각, 계속 알림은 알림 날짜), 그것도
  없으면 오늘이다. 상대 기록의 날짜는 other_date_field 값, 없으면 기록 시각이다.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal

from pydantic import Discriminator, Field, Tag
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.block import SEOUL, Block, EmptyConfig, RunContext, register_block
from app.models import Agent, Collection, Record
from app.records.spec import CollectionField, CollectionSpec, ViewFilter
from app.records.validation import project_record
from app.records.views import matches
from app.schemas.data import RecordCandidate

REF_OPS = ("exists_in", "not_exists_in")
# 같은 날 조건이 없는 참조는 최근 기록 이만큼만 본다(오래된 기록 전체를 읽지 않게).
MAX_REF_SCAN = 1000


class RecordRef(EmptyConfig):
    """다른 기록 참조: 조건에 맞는 기록이 (같은 날) 있는지·없는지."""

    op: Literal["exists_in", "not_exists_in"] = Field(
        title="확인 방식", description="exists_in=있으면 참, not_exists_in=없으면 참"
    )
    collection: str = Field(
        title="찾을 냉장고 기록",
        min_length=1,
        max_length=50,
        description=(
            "찾을 냉장고(컬렉션) key. 이 반찬에 없으면 내 다른 반찬의 같은 key 냉장고를 찾는다. "
            "예: 'shifts'(알바 근무 기록)"
        ),
    )
    rules: list[ViewFilter] = Field(
        title="상대 기록 조건",
        default_factory=list,
        max_length=20,
        description="상대 기록에 적용할 조건(모두 만족). 비우면 기록이 있기만 하면 된다",
    )
    same_day: bool = Field(
        title="같은 날만 보기", default=True, description="기준 날짜와 같은 날의 기록만 볼지"
    )
    date_field: str | None = Field(
        title="기준 날짜 항목",
        default=None,
        description="이 기록에서 기준 날짜로 쓸 날짜 필드 key. 없으면 기본 기준(알림 날짜·오늘)",
    )
    other_date_field: str | None = Field(
        title="상대 기록 날짜 항목",
        default=None,
        description="상대 기록의 날짜 필드 key. 없으면 기록 시각",
    )


def _rule_kind(value: Any) -> str:
    op = value.get("op") if isinstance(value, dict) else getattr(value, "op", None)
    return "ref" if op in REF_OPS else "filter"


Rule = Annotated[
    Annotated[ViewFilter, Tag("filter")] | Annotated[RecordRef, Tag("ref")],
    Discriminator(_rule_kind),
]


def _day_of(value: Any, kind: str) -> date | None:
    if not value:
        return None
    try:
        if kind == "datetime":
            return datetime.fromisoformat(value).astimezone(SEOUL).date()
        if kind == "date":
            return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return None


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(), SEOUL).astimezone(UTC)
    return start, start + timedelta(days=1)


@dataclass
class RecordLookup:
    """다른 기록 참조를 DB에서 확인한다. user_id 범위, 같은 판단 안에서는 결과를 재사용한다."""

    db: Session
    user_id: int
    agent_id: int | None
    _collections: dict[str, list[tuple[int, CollectionSpec]]] = field(default_factory=dict)
    _results: dict[tuple[str, str, date | None], bool] = field(default_factory=dict)

    def collections(self, key: str) -> list[tuple[int, CollectionSpec]]:
        if key not in self._collections:
            base = select(Collection).where(
                Collection.user_id == self.user_id,
                Collection.key == key,
                Collection.archived.is_(False),
            )
            rows = []
            if self.agent_id is not None:
                rows = list(self.db.scalars(base.where(Collection.agent_id == self.agent_id)))
            if not rows:
                rows = list(
                    self.db.scalars(
                        base.join(Agent, Agent.id == Collection.agent_id)
                        .where(Agent.user_id == self.user_id, Agent.enabled.is_(True))
                        .order_by(Collection.id)
                    )
                )
            self._collections[key] = [
                (row.id, CollectionSpec.model_validate(row.schema_json)) for row in rows
            ]
        return self._collections[key]

    def _rows(self, collection_id: int, ref: RecordRef, day: date | None) -> Iterator[Record]:
        query = select(Record).where(
            Record.user_id == self.user_id, Record.collection_id == collection_id
        )
        if day is not None and ref.other_date_field is None:
            start, end = _day_bounds(day)
            query = query.where(Record.occurred_at >= start, Record.occurred_at < end)
        query = query.order_by(Record.occurred_at.desc(), Record.id.desc()).limit(MAX_REF_SCAN)
        yield from self.db.scalars(query)

    def exists(self, ref: RecordRef, day: date | None, now: datetime) -> bool:
        cache_key = (ref.collection, ref.model_dump_json(), day)
        if cache_key in self._results:
            return self._results[cache_key]
        found = False
        for collection_id, spec in self.collections(ref.collection):
            fields = spec.field_map()
            for row in self._rows(collection_id, ref, day):
                values = project_record(spec, row.data_json)
                if day is not None and ref.other_date_field is not None:
                    other = fields.get(ref.other_date_field)
                    if other is None:
                        break
                    if _day_of(values.get(other.key), other.type) != day:
                        continue
                if all(
                    rule.field in fields
                    and matches(rule, values.get(rule.field), fields[rule.field].type, now)
                    for rule in ref.rules
                ):
                    found = True
                    break
            if found:
                break
        self._results[cache_key] = found
        return found


class Rules(EmptyConfig):
    rules: list[Rule] = Field(
        title="조건",
        max_length=50,
        description=(
            "조건 목록. 값 비교 {field, op, value} 또는 다른 기록 참조 "
            "{op: 'exists_in'|'not_exists_in', collection, rules, same_day}"
        ),
    )
    match: Literal["all", "any"] = Field(default="all", title="조건 조합")

    def filters(self) -> list[ViewFilter]:
        """값 비교 조건만(다른 기록 참조 제외)."""
        return [rule for rule in self.rules if isinstance(rule, ViewFilter)]

    def refs(self) -> list[RecordRef]:
        return [rule for rule in self.rules if isinstance(rule, RecordRef)]

    def check(self, spec: CollectionSpec) -> None:
        """이 기록 스키마로 검증할 수 있는 부분을 검증한다. 상대 냉장고는 실행 때 찾는다."""
        for rule in self.filters():
            spec.validate_filter(rule)
        fields = {f.key: f for f in spec.fields if not f.hidden}
        for ref in self.refs():
            if ref.date_field is not None and _date_type(fields.get(ref.date_field)) is None:
                raise ValueError("다른 기록 참조의 기준 날짜에는 날짜 필드가 필요합니다.")

    def accepts(
        self,
        values: dict[str, Any],
        spec: CollectionSpec,
        now: datetime,
        lookup: RecordLookup | None = None,
        anchor: datetime | None = None,
    ) -> bool:
        """조건을 판단한다. 다른 기록 참조가 있으면 lookup이 필요하다.

        anchor: date_field가 없는 같은 날 참조의 기준 시각. 없으면 now(오늘).
        """
        fields = spec.field_map()
        choose = all if self.match == "all" else any
        return choose(self._check(rule, values, fields, now, lookup, anchor) for rule in self.rules)

    @staticmethod
    def _check(
        rule: ViewFilter | RecordRef,
        values: dict[str, Any],
        fields: dict[str, CollectionField],
        now: datetime,
        lookup: RecordLookup | None,
        anchor: datetime | None,
    ) -> bool:
        if isinstance(rule, ViewFilter):
            return rule.field in fields and matches(
                rule, values.get(rule.field), fields[rule.field].type, now
            )
        if lookup is None:
            raise ValueError("다른 기록 참조 조건을 확인할 수 없습니다.")
        day: date | None = None
        if rule.same_day:
            own = fields.get(rule.date_field) if rule.date_field else None
            day = _day_of(values.get(own.key), own.type) if own else None
            if day is None:
                day = (anchor or now).astimezone(SEOUL).date()
        found = lookup.exists(rule, day, now)
        return found if rule.op == "exists_in" else not found


def _date_type(item: CollectionField | None) -> str | None:
    return item.type if item is not None and item.type in ("date", "datetime") else None


@register_block
class Condition(Block[Rules]):
    name = "condition"
    description = (
        "조건에 맞는 기록만 다음 단계로 보냅니다. 값 비교 외에 다른 기록 참조도 됩니다: "
        "exists_in(collection, rules, same_day=true)는 같은 날 조건에 맞는 다른 냉장고 기록이 "
        "있을 때, not_exists_in은 없을 때 참입니다(다른 반찬의 냉장고도 key로 찾습니다)."
    )
    config_schema = Rules
    input_keys = ("records",)
    output_keys = ("records",)

    async def run(self, ctx: RunContext, data: dict[str, Any], config: Rules) -> dict[str, Any]:
        kept = []
        lookup = RecordLookup(ctx.db, ctx.user_id, ctx.agent_id) if config.refs() else None
        for raw in data.get("records", []):
            item = RecordCandidate.model_validate(raw)
            view = ctx.get_collection(item.collection)
            if view and config.accepts(
                item.data, view.spec, ctx.now, lookup, anchor=item.occurred_at or ctx.now
            ):
                kept.append(raw)
        return {"records": kept}
