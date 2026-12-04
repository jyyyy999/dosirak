"""재료 카드 한 줄 요약.

모바일 `src/features/lunchbox/catalog.ts`의 `summary()`와 같은 문장을 만든다.

규칙을 바꾸면 양쪽을 같이 바꾸고, 양쪽 테스트의 같은 사례 표를 함께 고친다.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from pydantic import BaseModel


class CardMeta(Protocol):
    @property
    def category(self) -> str: ...

    @property
    def display_name(self) -> str: ...

    @property
    def description(self) -> str: ...

    @property
    def text_templates(self) -> list[str]: ...


class FieldLabel(BaseModel):
    key: str
    label: str


class CollectionLabels(BaseModel):
    key: str
    name: str
    fields: list[FieldLabel]


def js_string(value: Any) -> str:
    """자바스크립트 String(value)와 같은 문자열(모바일과 문장을 맞추려고)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list):
        return ",".join("" if v is None else js_string(v) for v in value)
    if isinstance(value, dict):
        return "[object Object]"
    return str(value)


def _subject_particle(name: str) -> str:
    last = ord(name[-1]) if name else 0
    return "가" if 0xAC00 <= last <= 0xD7A3 and (last - 0xAC00) % 28 == 0 else "이"


def card_summary(
    config: Mapping[str, Any] | None,
    meta: CardMeta | None,
    collections: Sequence[CollectionLabels] = (),
) -> str:
    values = dict(config or {})
    category = meta.category if meta else None
    source = next((c for c in collections if c.key == values.get("collection")), None)
    if category == "언제" and source:
        return source.name + "의 시간이 되면"
    for key in meta.text_templates if meta else []:
        if isinstance(values.get(key), str) and values[key]:
            return str(values[key])
    schedules = values.get("schedules")
    if isinstance(schedules, list):
        items = [s for s in schedules if isinstance(s, dict)]
        times = [s["time"] for s in items if isinstance(s.get("time"), str) and s["time"]]
        title = items[0].get("title") if items else None
        if times and isinstance(title, str) and title:
            return ", ".join(times) + "에 " + title
    if category == "언제" and values.get("collection"):
        return js_string(values["collection"]) + "의 시간이 되면"
    rules = values.get("rules")
    if category == "조건" and isinstance(rules, list) and rules and isinstance(rules[0], dict):
        rule = rules[0]
        if rule.get("op") == "=":
            fields = source.fields if source else [f for c in collections for f in c.fields]
            field = next((f for f in fields if f.key == rule.get("field")), None)
            name = field.label if field else js_string(rule.get("field"))
            return name + _subject_particle(name) + " " + js_string(rule.get("value")) + "일 때"
        if rule.get("op") in ("exists_in", "not_exists_in"):
            other = next((c for c in collections if c.key == rule.get("collection")), None)
            name = other.name if other else js_string(rule.get("collection"))
            return name + " 기록이 " + ("있으면" if rule["op"] == "exists_in" else "없으면")
    if isinstance(values.get("title"), str) and values["title"]:
        return str(values["title"])
    if meta:
        return meta.description or meta.display_name or "알 수 없는 재료"
    return "알 수 없는 재료"
