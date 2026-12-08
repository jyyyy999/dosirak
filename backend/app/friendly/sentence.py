"""반찬 설정을 빈칸 채우기 문장으로 만든다.

재료마다 app.catalog.SENTENCES의 문장 틀이 있고,
빈칸(slot)은 현재 설정 값과 설정 루트 기준 경로를 가진다.
모바일은 경로에 새 값을 써 넣은 설정을 그대로 검사·저장 API로 보낸다.
cron 트리거와 cron 반복 알림은 cron 칸 대신 요일(weekdays)·시각(times) 빈칸으로 나눈다.
이 두 경로는 설정에 없는 가상 경로라서 app.friendly.normalize.expand_friendly가
검사·저장 전에 cron으로 다시 합친다.
"""

import json
from collections.abc import Mapping, Sequence
from functools import cache
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from app.catalog import CATALOG, SENTENCES, SentencePart
from app.engine.block import BLOCK_REGISTRY, AgentConfig, DataChangedTrigger, ScheduleTrigger
from app.friendly.cron import (
    CUSTOM_LABEL,
    WEEKDAY_LABELS,
    WEEKDAYS,
    cron_to_slots,
    monthly_text,
    weekdays_text,
)

INPUT_PIPELINE = ("text_input", "llm_extract", "save_records")
SlotKind = Literal[
    "collection",
    "field",
    "values",
    "time",
    "times",
    "weekdays",
    "duration",
    "number",
    "text_template",
    "text",
]
type Path = list[str | int]

# 선택지 값 → 화면 이름. 재료 문장 틀에 labels가 없을 때 쓴다.
TERMS: dict[str, str] = {
    "week": "한 주",
    "month": "한 달",
    "day": "하루",
    "all": "모두 맞으면",
    "any": "하나라도 맞으면",
    "calendar": "일정",
    "reminders": "미리 알림",
    "summary": "요약",
    "minutes": "녹음 시간",
    "chars": "글자 수",
    "done": "완료",
    "snooze": "미루기",
    "once": "한 번",
    "yearly": "매년",
    "goal_remaining": "남은 목표",
    "above": "초과",
    "below": "미만",
    "small": "빠르게",
    "smart": "꼼꼼하게",
    "exists_in": "기록이 있음",
    "not_exists_in": "기록이 없음",
    "true": "켜요",
    "false": "꺼요",
}
# 화면에 보이면 안 되는 개발 용어(AGENTS.md 용어표).
_DEV_TERMS = ("컬렉션", "필드", "카테고리", "에이전트", "블록", "템플릿", " 키", "키(")
_OPS = {"=": "인", "!=": "이 아닌", "<": " 미만인", ">": " 초과인"}
_DATE_OPS = {"오늘": "오늘인", "이번주": "이번 주인", "지남": "지난", "비어있음": "비어 있는"}


class Choice(BaseModel):
    value: str | int | float | bool
    label: str


class Slot(BaseModel):
    kind: SlotKind
    title: str
    description: str | None = None
    options: list[Choice] | None = None
    unit: str | None = None
    multiple: bool | None = None
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None


class TextPart(BaseModel):
    text: str


class SlotPart(BaseModel):
    slot: Slot
    path: list[str | int]
    value: Any = None
    empty: str | None = Field(default=None, exclude=True)  # 값이 비었을 때 요약에 쓸 말


type Part = TextPart | SlotPart


class Sentence(BaseModel):
    parts: list[TextPart | SlotPart]


class FieldLike(Protocol):
    @property
    def key(self) -> str: ...

    @property
    def label(self) -> str: ...


class CollectionLike(Protocol):
    @property
    def key(self) -> str: ...

    @property
    def name(self) -> str: ...

    @property
    def fields(self) -> Sequence[Any]: ...


def _korean(text: str | None) -> str | None:
    """화면에 그대로 보여도 되는 한국어 문구만 남긴다(영문 키·자리표시자가 섞이면 버림)."""
    if not text or any(c.isascii() and c.isalpha() for c in text) or "{" in text:
        return None
    if any(term in text for term in _DEV_TERMS):
        return None
    return text if any("가" <= c <= "힣" for c in text) else None


def particle(word: str, vowel: str, consonant: str) -> str:
    last = ord(word[-1]) if word else 0
    return vowel if 0xAC00 <= last <= 0xD7A3 and (last - 0xAC00) % 28 == 0 else consonant


def object_particle(text: Any) -> str:
    """따옴표로 감싼 글 뒤의 목적격 조사. 끝 문장부호는 건너뛰고, 한글로 끝나지 않으면 '을(를)'."""
    word = str(text or "").rstrip(" ?!.,~…'\"")
    if not word or not "가" <= word[-1] <= "힣":
        return "을(를)"
    return particle(word, "를", "을")


# ---------------------------------------------------------------------------
# JSON Schema 탐색
# ---------------------------------------------------------------------------


@cache
def _block_schema(name: str) -> dict[str, Any]:
    schema: dict[str, Any] = BLOCK_REGISTRY[name].config_schema.model_json_schema()
    return schema


def _resolve(node: Mapping[str, Any], defs: Mapping[str, Any], want: str | None = None) -> dict:
    """$ref·anyOf를 풀어 실제 스키마 하나로. 바깥의 title·description·unit은 유지한다."""
    result = dict(node)
    while True:
        if "$ref" in result:
            target = defs[result.pop("$ref").rsplit("/", 1)[-1]]
            result = {**target, **{k: v for k, v in result.items() if k != "title"}}
            if "title" in node:
                result["title"] = node["title"]
            continue
        variants = [v for v in result.get("anyOf", []) if v.get("type") != "null"]
        if variants:
            resolved = [_resolve(v, defs) for v in variants]
            chosen = next(
                (v for v in resolved if want is not None and want in v.get("properties", {})),
                resolved[0],
            )
            outer = {k: v for k, v in result.items() if k != "anyOf"}
            result = {**chosen, **outer}
            continue
        return result


def schema_at(block: str, path: Sequence[str | int]) -> dict[str, Any]:
    """재료 config 스키마에서 경로(설정 안쪽 기준)의 스키마. 없으면 빈 dict."""
    root = _block_schema(block)
    defs = root.get("$defs", {})
    node: dict[str, Any] = dict(root)
    for key in path:
        node = _resolve(node, defs, key if isinstance(key, str) else None)
        if isinstance(key, int):
            node = node.get("items") or {}
        else:
            node = node.get("properties", {}).get(key) or {}
    return _resolve(node, defs)


# ---------------------------------------------------------------------------
# 값 읽기
# ---------------------------------------------------------------------------


_MISSING = object()


def read(root: Any, path: Sequence[str | int]) -> Any:
    for key in path:
        if isinstance(key, int) and isinstance(root, list) and 0 <= key < len(root):
            root = root[key]
        elif isinstance(key, str) and isinstance(root, Mapping) and key in root:
            root = root[key]
        else:
            return _MISSING
    return root


def _split(path: str) -> Path:
    return [int(p) if p.isdigit() else p for p in path.split(".")] if path else []


def _with_defaults(block: str, config: Mapping[str, Any]) -> dict[str, Any]:
    """기본값을 채운 설정. 검증에 실패하면 받은 값 그대로."""
    try:
        values: dict[str, Any] = (
            BLOCK_REGISTRY[block].config_schema.model_validate(dict(config)).model_dump(mode="json")
        )
    except ValueError:
        return dict(config)
    return {**values, **config}


def _when(rule: Any, values: Mapping[str, Any]) -> bool:
    if rule is None:
        return True
    if isinstance(rule, str):
        found = read(values, _split(rule))
        return found is not _MISSING and bool(found)
    if isinstance(rule, list):
        return all(_when(r, values) for r in rule)
    found = {k: read(values, _split(k)) for k in rule}
    return all((None if found[k] is _MISSING else found[k]) == v for k, v in rule.items())


# ---------------------------------------------------------------------------
# 빈칸 만들기
# ---------------------------------------------------------------------------


class Builder:
    """한 반찬의 문장을 만든다. collections는 이 반찬이 쓸 수 있는 냉장고(key → 스키마)."""

    def __init__(self, collections: Mapping[str, CollectionLike]) -> None:
        self.collections = collections

    # --- 선택지 ---------------------------------------------------------------------------

    def _fields(self, key: Any) -> list[Any]:
        sources = [self.collections[key]] if key in self.collections else self.collections.values()
        seen: dict[str, Any] = {}
        for source in sources:
            for f in source.fields:
                if not getattr(f, "hidden", False) and f.key not in seen:
                    seen[f.key] = f
        return list(seen.values())

    def _field(self, collection: Any, key: Any) -> Any:
        return next((f for f in self._fields(collection) if f.key == key), None)

    def _options(
        self,
        kind: str,
        schema: Mapping[str, Any],
        labels: Mapping[str, str] | None,
        collection: Any,
    ) -> list[Choice] | None:
        item = schema.get("items", schema) if schema.get("type") == "array" else schema
        if labels:
            choices = [
                Choice(value={"true": True, "false": False}.get(k, k), label=v)
                for k, v in labels.items()
                if v
            ]
            enum = item.get("enum")
            return [c for c in choices if not enum or c.value in enum] or choices
        if kind == "collection":
            return [Choice(value=c.key, label=c.name) for c in self.collections.values()]
        if kind == "field":
            return [Choice(value=f.key, label=f.label) for f in self._fields(collection)]
        if kind == "weekdays":
            return [Choice(value=d, label=WEEKDAY_LABELS[d] + "요일") for d in WEEKDAYS]
        if kind != "values":
            return None
        if item.get("type") == "boolean":
            return [
                Choice(value=True, label=TERMS["true"]),
                Choice(value=False, label=TERMS["false"]),
            ]
        enum = item.get("enum") or ([item["const"]] if "const" in item else None)
        if enum:
            return [
                Choice(value=v, label=TERMS.get(str(v)) or _korean(str(v)) or f"선택 {i + 1}")
                for i, v in enumerate(enum)
            ]
        return None

    def slot(
        self,
        kind: str,
        path: Path,
        value: Any,
        schema: Mapping[str, Any],
        *,
        labels: Mapping[str, str] | None = None,
        collection: Any = None,
        title: str | None = None,
    ) -> SlotPart:
        array = schema.get("type") == "array"
        item = schema.get("items", {}) if array else schema
        description = _korean((schema.get("description") or "").split(".")[0].strip())
        numeric = kind in ("number", "duration")
        slot_title = title or _korean(schema.get("title")) or "설정 값"
        if value is None and kind == "weekdays":
            value = []
        return SlotPart(
            slot=Slot(
                kind=kind,  # type: ignore[arg-type]
                title=slot_title,
                description=description if description != slot_title else None,
                options=self._options(kind, schema, labels, collection),
                unit=schema.get("unit") or item.get("unit"),
                multiple=True if array or kind == "times" else None,
                minimum=item.get("minimum") if numeric else None,
                maximum=item.get("maximum") if numeric else None,
                step=(0.1 if item.get("type") == "number" else 1) if numeric else None,
            ),
            path=path,
            value=value,
        )

    # --- 재료 한 개 -----------------------------------------------------------------------

    def block_parts(
        self, block: str, config: Mapping[str, Any], base: Path, source: Any = None
    ) -> list[Part]:
        """재료 한 개의 문장. base는 설정 루트에서 이 재료 config까지의 경로."""
        template = SENTENCES.get(block)
        if template is None or block not in BLOCK_REGISTRY:
            name = CATALOG.get(block, ("알 수 없는 재료",))[0]
            return [TextPart(text=f"{name} 재료를 실행해요.")]
        values = _with_defaults(block, config)
        collection = values.get("collection") or source
        parts: list[Part] = []
        for item in template:
            if not _when(item.get("when"), values):
                continue
            if "text" in item:
                parts.append(TextPart(text=item["text"]))
                continue
            parts.extend(self._template_slot(block, item, values, base, collection))
        return _drop_repeated_record_word(parts)

    def _template_slot(
        self, block: str, item: SentencePart, values: Mapping[str, Any], base: Path, collection: Any
    ) -> list[Part]:
        rel = _split(item["slot"])
        kind = item["kind"]
        value = read(values, rel)
        value = None if value is _MISSING else value
        if kind == "rules":
            return self._rules(block, rel, value, base, collection)
        if kind == "schedules":
            return self._schedules(block, rel, value or [], base)
        schema = schema_at(block, rel)
        if value is None and "default" in schema:
            value = schema["default"]
        part = self.slot(
            kind, base + rel, value, schema, labels=item.get("labels"), collection=collection
        )
        part.empty = item.get("empty")
        return [part]

    def _rules(self, block: str, rel: Path, value: Any, base: Path, collection: Any) -> list[Part]:
        rules = value.get("rules") if isinstance(value, Mapping) else None
        if not rules:
            return [TextPart(text="모든")]
        joiner = " 또는 " if value.get("match") == "any" else " 그리고 "
        parts: list[Part] = []
        for i, rule in enumerate(rules):
            if not isinstance(rule, Mapping):
                continue
            if parts:
                parts.append(TextPart(text=joiner))
            here = [*rel, "rules", i]
            op = rule.get("op")
            if op in ("exists_in", "not_exists_in"):
                if rule.get("same_day", True):
                    parts.append(TextPart(text="같은 날 "))
                schema = schema_at(block, [*here, "collection"])
                parts.append(
                    self.slot(
                        "collection", [*base, *here, "collection"], rule.get("collection"), schema
                    )
                )
                parts.append(TextPart(text=" 기록이 있는" if op == "exists_in" else " 기록이 없는"))
                continue
            field_schema = schema_at(block, [*here, "field"])
            parts.append(
                self.slot(
                    "field",
                    [*base, *here, "field"],
                    rule.get("field"),
                    field_schema,
                    collection=collection,
                )
            )
            if op in _DATE_OPS:
                parts.append(TextPart(text=f" 항목이 {_DATE_OPS[op]}"))
                continue
            parts.append(TextPart(text=" 항목이 "))
            parts.append(self._rule_value(block, here, base, rule, collection))
            parts.append(TextPart(text=_OPS.get(str(op), "인")))
        return parts or [TextPart(text="모든")]

    def _rule_value(
        self, block: str, here: Path, base: Path, rule: Mapping[str, Any], collection: Any
    ) -> SlotPart:
        field = self._field(collection, rule.get("field"))
        kind, labels = "text", None
        field_type = getattr(field, "type", None)
        if field_type == "select" and getattr(field, "options", None):
            kind, labels = "values", {o: o for o in field.options}
        elif field_type == "bool":
            kind, labels = "values", {"true": "체크", "false": "미체크"}
        elif field_type in ("number", "integer"):
            kind = "number"
        schema = {"title": "비교할 값"}
        return self.slot(kind, [*base, *here, "value"], rule.get("value"), schema, labels=labels)

    def _schedules(self, block: str, rel: Path, value: list[Any], base: Path) -> list[Part]:
        parts: list[Part] = []
        for j, schedule in enumerate(value):
            if not isinstance(schedule, Mapping):
                continue
            if parts:
                parts.append(TextPart(text=", "))
            here = [*base, *rel, j]
            item_schema = [*rel, j]
            cron = schedule.get("cron")
            if isinstance(cron, str):
                parts.extend(self.when_parts(cron, here, "알림"))
            else:
                parts.append(
                    self.slot(
                        "weekdays",
                        [*here, "weekdays"],
                        schedule.get("weekdays"),
                        schema_at(block, [*item_schema, "weekdays"]),
                    )
                )
                parts.append(TextPart(text=" "))
                parts.append(
                    self.slot(
                        "time",
                        [*here, "time"],
                        schedule.get("time"),
                        schema_at(block, [*item_schema, "time"]),
                    )
                )
                parts.append(TextPart(text="에 "))
            title = schedule.get("title")
            parts.append(TextPart(text="'"))
            parts.append(
                self.slot(
                    "text", [*here, "title"], title, schema_at(block, [*item_schema, "title"])
                )
            )
            parts.append(TextPart(text="'" + object_particle(title)))
        return parts or [TextPart(text="정한 알림이 없어요. 그래도")]

    # --- 시간 -----------------------------------------------------------------------------

    def when_parts(self, cron: str, here: Path, noun: str, suffix: str = "에 ") -> list[Part]:
        """cron을 요일·시각 빈칸으로. here는 cron을 가진 객체의 경로(가상 경로 times·weekdays)."""
        slots = cron_to_slots(cron)
        if slots is None:
            return [TextPart(text=f"{monthly_text(cron) or CUSTOM_LABEL}{suffix}")]
        return [
            self.slot("weekdays", [*here, "weekdays"], slots.weekdays, {}, title=f"{noun} 요일"),
            TextPart(text=" "),
            self.slot("times", [*here, "times"], slots.times, {}, title=f"{noun} 시각"),
            TextPart(text=suffix),
        ]

    def trigger_parts(self, config: AgentConfig) -> list[Part]:
        """'매일 08:00에 ' 처럼 반찬이 언제 실행되는지.

        내부 실행(internal 표시)과 데이터 변경 트리거는 사용자가 정한 때가 아니라서 넣지 않는다.
        빈칸 경로는 원래 트리거 순서(triggers[i])를 그대로 쓴다.
        """
        shown = [
            (i, t)
            for i, t in enumerate(config.triggers)
            if not getattr(t, "internal", False) and not isinstance(t, DataChangedTrigger)
        ]
        parts: list[Part] = []
        for n, (i, trigger) in enumerate(shown):
            last = n == len(shown) - 1
            if isinstance(trigger, ScheduleTrigger):
                parts.extend(
                    self.when_parts(trigger.cron, ["triggers", i], "실행", "에 " if last else ", ")
                )
                continue
            parts.append(TextPart(text="직접 입력할 때" + (" " if last else ", ")))
        return parts

    # --- 반찬 전체 ------------------------------------------------------------------------

    def agent(self, config: AgentConfig) -> list[Part]:
        parts = self.trigger_parts(config)
        source = None
        steps = config.steps
        i = 0
        while i < len(steps):
            names = tuple(s.block for s in steps[i : i + 3])
            if names == INPUT_PIPELINE:
                key = steps[i + 1].config.get("collection")
                schema = (
                    schema_at("llm_extract", ["collection"])
                    if "llm_extract" in BLOCK_REGISTRY
                    else {}
                )
                parts.append(TextPart(text="말로 "))
                parts.append(
                    self.slot("collection", ["steps", i + 1, "config", "collection"], key, schema)
                )
                parts.append(TextPart(text="에 기록하기. "))
                source = key
                i += 3
                continue
            step = steps[i]
            parts.extend(self.block_parts(step.block, step.config, ["steps", i, "config"], source))
            parts.append(TextPart(text=" "))
            block = BLOCK_REGISTRY.get(step.block)
            if step.config.get("collection") and block and "records" in block.output_keys:
                source = step.config["collection"]
            i += 1
        for j, output in enumerate(config.outputs):
            if output.trigger is not None:
                parts.extend(
                    self.when_parts(output.trigger.cron, ["outputs", j, "trigger"], "실행")
                )
            parts.extend(
                self.block_parts(output.block, output.config, ["outputs", j, "config"], source)
            )
            parts.append(TextPart(text=" "))
        return merge_text(parts)


def _collection_name(part: SlotPart) -> str:
    return next((o.label for o in part.slot.options or [] if o.value == part.value), "")


def _drop_repeated_record_word(parts: list[Part]) -> list[Part]:
    """'복용 기록 기록을'처럼 냉장고 이름이 '기록'으로 끝나면 뒤에 붙는 ' 기록'을 뺀다."""
    result = list(parts)
    for i, part in enumerate(result[:-1]):
        after = result[i + 1]
        if (
            isinstance(part, SlotPart)
            and part.slot.kind == "collection"
            and _collection_name(part).endswith("기록")
            and isinstance(after, TextPart)
            and after.text.startswith(" 기록")
        ):
            result[i + 1] = TextPart(text=after.text.removeprefix(" 기록"))
    return result


def merge_text(parts: Sequence[Part]) -> list[Part]:
    """이어진 글 조각을 합치고 앞뒤 공백을 정리한다."""
    merged: list[Part] = []
    for part in parts:
        if isinstance(part, TextPart) and merged and isinstance(merged[-1], TextPart):
            merged[-1] = TextPart(text=merged[-1].text + part.text)
        else:
            merged.append(part)
    while merged and isinstance(merged[-1], TextPart) and not merged[-1].text.strip():
        merged.pop()
    if merged and isinstance(merged[-1], TextPart):
        merged[-1] = TextPart(text=merged[-1].text.rstrip())
    if merged and isinstance(merged[0], TextPart):
        merged[0] = TextPart(text=merged[0].text.lstrip())
    return [p for p in merged if not isinstance(p, TextPart) or p.text]


def build_sentence(config: AgentConfig, collections: Mapping[str, CollectionLike]) -> Sentence:
    return Sentence(parts=Builder(collections).agent(config))


# ---------------------------------------------------------------------------
# 글로 바꾸기(카드 요약)
# ---------------------------------------------------------------------------


def slot_label(slot: Slot, value: Any) -> str:
    if slot.kind == "weekdays" and isinstance(value, list):
        return weekdays_text(value)
    if isinstance(value, list):
        if not value:
            return "매일" if slot.kind == "weekdays" else "없음"
        return "·".join(slot_label(slot, v) for v in value)
    if value is None or value == "":
        return "비어 있음"
    options = slot.options or []
    for option in options:
        if option.value == value and type(option.value) is type(value):
            return option.label
    if slot.kind in ("collection", "field"):
        return "선택 안 됨"
    if isinstance(value, bool):
        return TERMS[str(value).lower()]
    if isinstance(value, int | float):
        number = int(value) if float(value).is_integer() else value
        return f"{number:,}{slot.unit or ''}"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def plain_text(parts: Sequence[Part], collections: Mapping[str, CollectionLike] = {}) -> str:
    fields = {f.key: f.label for c in collections.values() for f in c.fields}
    out = []
    for part in parts:
        if isinstance(part, TextPart):
            out.append(part.text)
        elif part.slot.kind == "text_template" and isinstance(part.value, str):
            out.append(
                "".join(
                    "{" + fields.get(piece, piece) + "}" if i % 2 else piece
                    for i, piece in enumerate(part.value.replace("}", "{").split("{"))
                )
            )
        elif part.empty and part.value in (None, "", []):
            out.append(part.empty)
        else:
            out.append(slot_label(part.slot, part.value))
    return "".join(out).strip()


def block_text(
    block: str, config: Mapping[str, Any], collections: Sequence[CollectionLike] = ()
) -> str:
    """재료 한 개의 문장을 값까지 채운 글로(카드 요약)."""
    fridge = {c.key: c for c in collections}
    return plain_text(Builder(fridge).block_parts(block, config, ["config"]), fridge)


# 조건 재료: 고급 화면의 '이럴 때만' 묶음과 같다(앱 slotGroup의 CONDITION_BLOCKS).
CONDITION_BLOCKS = ("condition", "active_period")


def condition_text(config: AgentConfig, collections: Mapping[str, CollectionLike]) -> str | None:
    """조건 재료만 짧게(예: '금액 항목이 30,000원 이상인 기록만'). 조건 재료가 없으면 None."""
    builder = Builder(collections)
    texts: list[str] = []
    for section, specs in (("steps", config.steps), ("outputs", config.outputs)):
        for i, spec in enumerate(specs):
            if spec.block not in CONDITION_BLOCKS or spec.block not in BLOCK_REGISTRY:
                continue
            base: Path = [section, i, "config"]
            if spec.block == "condition":
                values = _with_defaults(spec.block, spec.config)
                parts = builder._rules(spec.block, [], values, base, values.get("collection"))
                text = plain_text(parts, collections) + " 기록만"
            else:
                text = plain_text(builder.block_parts(spec.block, spec.config, base), collections)
                text = text.removesuffix(" 실행해요.")
            if text.strip():
                texts.append(text.strip())
    return " · ".join(texts) or None
