"""설정 diff → 사람이 읽는 한국어 요약. LLM을 쓰지 않고 코드로 만든다.

예: "주간 리포트: 일요일 21시 → 매일 21시", "예산 알림 · 월 예산: 500,000원 → 400,000원"

라벨 규칙 (블록 작성자 W3~W6 참고)
- 블록 라벨: config_schema의 model_config["title"] → config_schema docstring 첫 줄 → 블록 이름 순.
  예: class WeeklyReportConfig(BaseModel): \"\"\"주간 리포트\"\"\"
- 필드 라벨·단위: Field(description="라벨(단위). 부가 설명") 형식을 읽는다.
  첫 '(' 또는 '.' 앞까지가 라벨, 라벨 바로 뒤 괄호가 단위다(숫자가 들어 있으면 단위로 보지 않음).
  예: "월 예산(원)" → '월 예산', 500000 → "500,000원" / "알림 기준(%)" → [80, 100] → "80%, 100%"
  description이 없으면 필드 이름을 그대로 쓴다.
- 값 비교는 config_schema 기본값을 채운 실효값으로 한다.
  (생략된 기본값과 같은 값을 명시해도 변경으로 보지 않는다.)
"""

import json
import re
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from app.editor.jsonpatch import json_equal
from app.engine.block import BLOCK_REGISTRY, AgentConfig, Block, ManualInputTrigger
from app.records.spec import AGG_LABELS, PERIOD_LABELS, TYPE_LABELS

_MISSING: Any = object()
_LABEL_RE = re.compile(r"^\s*(?P<label>[^(.\n]+?)\s*(?:\((?P<unit>[^()\n]{1,12})\))?\s*(?:[.\n]|$)")
_DIGIT_RE = re.compile(r"\d")

TRIGGER_LABELS = {
    "manual_input": "직접 입력",
    "schedule": "예약 실행",
    "data_changed": "데이터 변경 시 실행",
}
INPUT_KIND_LABELS = {
    "sms_text": "결제 문자",
    "statement_file": "카드 명세서",
    "receipt_image": "영수증 사진",
    "text": "텍스트",
}
ENTITY_LABELS = {
    "transactions": "거래",
    "courses": "수업",
    "assignments": "과제",
    "category_rules": "분류 규칙",
}
_DOW_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_DOW_KO = dict(zip(_DOW_ORDER, ["월", "화", "수", "목", "금", "토", "일"], strict=True))

Registry = Mapping[str, type[Block[Any]]]


# ---------------------------------------------------------------------------
# 라벨
# ---------------------------------------------------------------------------


def parse_description(description: str | None) -> tuple[str | None, str]:
    """Field description → (라벨, 단위). 라벨을 못 찾으면 (None, "")."""
    if not description:
        return None, ""
    match = _LABEL_RE.match(description)
    if match is None:
        return None, ""
    unit = match.group("unit") or ""
    if _DIGIT_RE.search(unit):
        unit = ""
    return match.group("label").strip(), unit.strip()


def block_label(name: str, registry: Registry) -> str:
    cls = registry.get(name)
    if cls is None:
        return name
    schema = cls.config_schema
    title = schema.model_config.get("title")
    if title:
        return str(title)
    doc = schema.__doc__
    if doc and doc.strip():
        return doc.strip().splitlines()[0].strip().rstrip(".")
    return name


def field_label(schema: type[BaseModel] | None, field: str) -> tuple[str, str]:
    if schema is None or field not in schema.model_fields:
        return field, ""
    label, unit = parse_description(schema.model_fields[field].description)
    return label or field, unit


# ---------------------------------------------------------------------------
# 값 표시
# ---------------------------------------------------------------------------


def format_value(value: Any, unit: str = "") -> str:
    if value is _MISSING or value is None:
        return "없음"
    if isinstance(value, bool):
        return "켜짐" if value else "꺼짐"
    if isinstance(value, int):
        return f"{value:,}{unit}"
    if isinstance(value, float):
        return f"{value:g}{unit}"
    if isinstance(value, str):
        return value if value else "(빈 값)"
    if isinstance(value, list):
        if not value:
            return "없음"
        if all(not isinstance(item, dict | list) for item in value):
            return ", ".join(format_value(item, unit) for item in value)
    if isinstance(value, dict):
        if not value:
            return "없음"
        if all(not isinstance(item, dict | list) for item in value.values()):
            return ", ".join(f"{key} {format_value(item, unit)}" for key, item in value.items())
    return json.dumps(value, ensure_ascii=False)


def _dow_text(field: str) -> str | None:
    days: set[str] = set()
    for part in field.split(","):
        if part == "*":
            return None
        if "-" in part:
            start, end = part.split("-")
            i, j = _DOW_ORDER.index(start), _DOW_ORDER.index(end)
            if i > j:
                return None
            days.update(_DOW_ORDER[i : j + 1])
        else:
            days.add(part)
    if len(days) == 7:
        return "매일"
    if days == set(_DOW_ORDER[:5]):
        return "평일"
    if days == {"sat", "sun"}:
        return "주말"
    ordered = [day for day in _DOW_ORDER if day in days]
    return "·".join(_DOW_KO[day] for day in ordered) + "요일"


def humanize_cron(expr: str) -> str:
    """Asia/Seoul cron → "매일 21시", "일요일 21시", "평일 9시 30분", "매월 1일 9시".

    흔한 형태만 바꾸고 나머지는 원문을 보여준다.
    """
    fallback = f"cron '{expr}'"
    fields = expr.split()
    if len(fields) != 5:
        return fallback
    minute, hour, dom, month, dow = fields
    if not (minute.isdigit() and hour.isdigit()) or month != "*":
        return fallback
    at = f"{int(hour)}시" + (f" {int(minute)}분" if int(minute) else "")
    try:
        if dom == "*" and dow == "*":
            return f"매일 {at}"
        if dom == "*":
            days = _dow_text(dow)
            return f"{days} {at}" if days else fallback
        if dow == "*" and dom.isdigit():
            return f"매월 {int(dom)}일 {at}"
    except ValueError:
        return fallback
    return fallback


# ---------------------------------------------------------------------------
# 트리거
# ---------------------------------------------------------------------------


def _input_kinds(trigger: Mapping[str, Any]) -> str:
    kinds = [INPUT_KIND_LABELS.get(kind, kind) for kind in trigger.get("accepts", [])]
    return ", ".join(kinds) if kinds else "없음"


def describe_trigger(trigger: Mapping[str, Any]) -> str:
    kind = trigger.get("type")
    if kind == "manual_input":
        return f"직접 입력({_input_kinds(trigger)})" if trigger.get("accepts") else "직접 입력"
    if kind == "schedule":
        return f"예약 실행({humanize_cron(str(trigger.get('cron', '')))})"
    if kind == "data_changed":
        entity = str(trigger.get("entity", ""))
        return f"{ENTITY_LABELS.get(entity, entity)} 변경 시 실행"
    return json.dumps(dict(trigger), ensure_ascii=False)


def _trigger_change(old: Mapping[str, Any], new: Mapping[str, Any]) -> str:
    kind = old.get("type")
    if kind == "schedule":
        return f"예약 실행: {humanize_cron(old['cron'])} → {humanize_cron(new['cron'])}"
    if kind == "manual_input":
        label, _ = field_label(ManualInputTrigger, "accepts")
        return f"직접 입력 · {label}: {_input_kinds(old)} → {_input_kinds(new)}"
    return f"트리거 변경: {describe_trigger(old)} → {describe_trigger(new)}"


def _trigger_lines(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[str]:
    removed = list(old)
    added = list(new)
    # 그대로 남은 트리거는 지운다(순서 변경은 의미가 없으므로 무시).
    for trigger in list(removed):
        for index, candidate in enumerate(added):
            if json_equal(trigger, candidate):
                removed.remove(trigger)
                del added[index]
                break
    lines: list[str] = []
    # 같은 종류끼리 짝지으면 "변경"으로 보여준다.
    for trigger in list(removed):
        for index, candidate in enumerate(added):
            if candidate.get("type") == trigger.get("type"):
                lines.append(_trigger_change(trigger, candidate))
                removed.remove(trigger)
                del added[index]
                break
    lines += [f"트리거 삭제: {describe_trigger(trigger)}" for trigger in removed]
    lines += [f"트리거 추가: {describe_trigger(trigger)}" for trigger in added]
    return lines


# ---------------------------------------------------------------------------
# steps / outputs
# ---------------------------------------------------------------------------


def _schema(name: str, registry: Registry) -> type[BaseModel] | None:
    cls = registry.get(name)
    return cls.config_schema if cls is not None else None


def _effective_config(name: str, config: Mapping[str, Any], registry: Registry) -> dict[str, Any]:
    schema = _schema(name, registry)
    if schema is None:
        return dict(config)
    try:
        return schema.model_validate(dict(config)).model_dump(mode="json")
    except ValueError:
        return dict(config)


def _ordered_keys(schema: type[BaseModel] | None, *dicts: Mapping[str, Any]) -> list[str]:
    keys = list(schema.model_fields) if schema is not None else []
    extra = sorted({key for d in dicts for key in d} - set(keys))
    return [key for key in keys if any(key in d for d in dicts)] + extra


def _when(trigger: Mapping[str, Any] | None) -> str:
    if not trigger:
        return "실행 직후"
    return humanize_cron(str(trigger.get("cron", "")))


def _config_lines(
    name: str,
    old_raw: Mapping[str, Any],
    new_raw: Mapping[str, Any],
    registry: Registry,
) -> list[str]:
    schema = _schema(name, registry)
    label = block_label(name, registry)
    old = _effective_config(name, old_raw, registry)
    new = _effective_config(name, new_raw, registry)
    lines: list[str] = []
    for key in _ordered_keys(schema, old, new):
        before, after = old.get(key, _MISSING), new.get(key, _MISSING)
        if before is not _MISSING and after is not _MISSING and json_equal(before, after):
            continue
        f_label, unit = field_label(schema, key)
        before_dict = before if isinstance(before, dict) else None
        after_dict = after if isinstance(after, dict) else None
        if (before_dict is not None or after_dict is not None) and all(
            value is _MISSING or value is None or isinstance(value, dict)
            for value in (before, after)
        ):
            b, a = before_dict or {}, after_dict or {}
            for sub in [*b, *[k for k in a if k not in b]]:
                sub_before, sub_after = b.get(sub, _MISSING), a.get(sub, _MISSING)
                if sub_before is not _MISSING and sub_after is not _MISSING:
                    if json_equal(sub_before, sub_after):
                        continue
                lines.append(
                    f"{label} · {f_label} · {sub}: "
                    f"{format_value(sub_before, unit)} → {format_value(sub_after, unit)}"
                )
            continue
        before_text, after_text = format_value(before, unit), format_value(after, unit)
        lines.append(f"{label} · {f_label}: {before_text} → {after_text}")
    return lines


def _added_line(spec: Mapping[str, Any], registry: Registry, *, output: bool) -> str:
    name = str(spec.get("block"))
    schema = _schema(name, registry)
    parts: list[str] = []
    if output and spec.get("trigger"):
        parts.append(_when(spec.get("trigger")))
    for key, value in dict(spec.get("config") or {}).items():
        f_label, unit = field_label(schema, key)
        parts.append(f"{f_label} {format_value(value, unit)}")
    details = f" ({' · '.join(parts)})" if parts else ""
    return f"추가: {block_label(name, registry)}{details}"


def _spec_lines(
    old: list[dict[str, Any]],
    new: list[dict[str, Any]],
    registry: Registry,
    *,
    output: bool,
) -> list[str]:
    # 블록 이름으로 짝짓는다. 같은 블록이 여러 번이면 등장 순서대로.
    old_by_name: dict[str, list[int]] = {}
    for index, spec in enumerate(old):
        old_by_name.setdefault(str(spec.get("block")), []).append(index)
    pairs: list[tuple[int, int]] = []
    added: list[int] = []
    used: dict[str, int] = {}
    for index, spec in enumerate(new):
        name = str(spec.get("block"))
        candidates = old_by_name.get(name, [])
        position = used.get(name, 0)
        if position < len(candidates):
            pairs.append((candidates[position], index))
            used[name] = position + 1
        else:
            added.append(index)
    paired_old = {old_index for old_index, _ in pairs}
    removed = [index for index in range(len(old)) if index not in paired_old]

    lines: list[str] = []
    for old_index, new_index in pairs:
        before, after = old[old_index], new[new_index]
        name = str(after.get("block"))
        if output and not json_equal(before.get("trigger"), after.get("trigger")):
            lines.append(
                f"{block_label(name, registry)}: "
                f"{_when(before.get('trigger'))} → {_when(after.get('trigger'))}"
            )
        lines += _config_lines(
            name, before.get("config") or {}, after.get("config") or {}, registry
        )
    lines += [f"삭제: {block_label(str(old[i].get('block')), registry)}" for i in removed]
    lines += [_added_line(new[i], registry, output=output) for i in added]

    old_order = [old_index for old_index, _ in pairs]
    if old_order != sorted(old_order):
        labels = [block_label(str(spec.get("block")), registry) for spec in new]
        lines.append(f"{'출력' if output else '실행'} 순서 변경: {' → '.join(labels)}")
    return lines


# ---------------------------------------------------------------------------
# collections
# ---------------------------------------------------------------------------


def _field_title(field: Mapping[str, Any]) -> str:
    """'RPE(숫자)', '무게(숫자, kg)'."""
    type_label = TYPE_LABELS.get(str(field.get("type")), str(field.get("type")))
    unit = field.get("unit")
    return f"{field.get('label')}({type_label}{', ' + str(unit) if unit else ''})"


def _summary_title(summary: Mapping[str, Any], fields: Mapping[str, Mapping[str, Any]]) -> str:
    field_key = summary.get("field")
    target = fields.get(str(field_key)) if field_key else None
    what = str(target.get("label")) if target else (str(field_key) if field_key else "기록")
    period = PERIOD_LABELS.get(str(summary.get("period")), str(summary.get("period")))
    agg = AGG_LABELS.get(str(summary.get("agg")), str(summary.get("agg")))
    return f"{summary.get('label')}({what} {period} {agg})"


def _field_change_lines(
    name: str, before: Mapping[str, Any], after: Mapping[str, Any]
) -> list[str]:
    label = str(after.get("label"))
    if not before.get("hidden") and after.get("hidden"):
        return [f"{name}: 필드 '{label}' 숨김"]
    lines: list[str] = []
    if before.get("hidden") and not after.get("hidden"):
        lines.append(f"{name}: 필드 '{label}' 다시 표시")
    if before.get("label") != after.get("label"):
        lines.append(f"{name}: 필드 이름 '{before.get('label')}' → '{label}'")
    if before.get("type") != after.get("type"):
        old_type = TYPE_LABELS.get(str(before.get("type")), str(before.get("type")))
        new_type = TYPE_LABELS.get(str(after.get("type")), str(after.get("type")))
        lines.append(f"{name}: 필드 '{label}' 타입 {old_type} → {new_type}")
    if before.get("formula") != after.get("formula"):
        lines.append(
            f"{name}: 필드 '{label}' 계산식 {before.get('formula')} → {after.get('formula')}"
        )
    if before.get("unit") != after.get("unit"):
        lines.append(
            f"{name}: 필드 '{label}' 단위 "
            f"{format_value(before.get('unit'))} → {format_value(after.get('unit'))}"
        )
    if not json_equal(before.get("options"), after.get("options")):
        lines.append(
            f"{name}: 필드 '{label}' 선택지 "
            f"{format_value(before.get('options'))} → {format_value(after.get('options'))}"
        )
    if bool(before.get("required")) != bool(after.get("required")):
        lines.append(
            f"{name}: 필드 '{label}' {'필수로 변경' if after.get('required') else '선택으로 변경'}"
        )
    return lines


def _display_lines(
    name: str,
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    old_fields: Mapping[str, Mapping[str, Any]],
    new_fields: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    lines: list[str] = []
    old_primary, new_primary = before.get("primary_field"), after.get("primary_field")
    if old_primary != new_primary:
        old_label = old_fields.get(str(old_primary), {}).get("label", old_primary)
        new_label = new_fields.get(str(new_primary), {}).get("label", new_primary)
        lines.append(f"{name}: 대표 필드 {format_value(old_label)} → {format_value(new_label)}")
    old_summaries = list(before.get("summaries") or [])
    new_summaries = list(after.get("summaries") or [])
    for summary in old_summaries:
        if not any(json_equal(summary, other) for other in new_summaries):
            lines.append(f"{name}: 요약 삭제 '{_summary_title(summary, old_fields)}'")
    for summary in new_summaries:
        if not any(json_equal(summary, other) for other in old_summaries):
            lines.append(f"{name}: 요약 추가 '{_summary_title(summary, new_fields)}'")
    return lines


def _collection_lines(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[str]:
    """컬렉션 변경 요약. 예: "운동 기록: 필드 'RPE(숫자)' 추가", "운동 기록: 필드 '메모' 숨김"."""
    old_by_key = {str(item.get("key")): item for item in old}
    new_keys = {str(item.get("key")) for item in new}
    lines: list[str] = []
    for collection in new:
        name = str(collection.get("name"))
        before = old_by_key.get(str(collection.get("key")))
        if before is None:
            fields = ", ".join(
                _field_title(field)
                for field in collection.get("fields", [])
                if not field.get("hidden")
            )
            lines.append(f"기록 추가: {name} (필드: {fields})")
            continue
        if before.get("name") != name:
            lines.append(f"기록 이름: {before.get('name')} → {name}")
        if before.get("views", []) != collection.get("views", []):
            lines.append(
                f"{name}: 보기 변경 {format_value(before.get('views', []))} → "
                f"{format_value(collection.get('views', []))}"
            )
        old_fields = {str(field.get("key")): field for field in before.get("fields", [])}
        new_fields = {str(field.get("key")): field for field in collection.get("fields", [])}
        for key, field in new_fields.items():
            previous = old_fields.get(key)
            if previous is None:
                lines.append(f"{name}: 필드 '{_field_title(field)}' 추가")
            else:
                lines += _field_change_lines(name, previous, field)
        for key, field in old_fields.items():
            if key not in new_fields and not field.get("hidden"):
                lines.append(f"{name}: 필드 '{field.get('label')}' 숨김")
        lines += _display_lines(
            name,
            before.get("display") or {},
            collection.get("display") or {},
            old_fields,
            new_fields,
        )
    for key, collection in old_by_key.items():
        if key not in new_keys:
            lines.append(f"기록 보관: {collection.get('name')} (저장된 기록은 유지)")
    return lines


def _normalize(config: AgentConfig | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(config, AgentConfig):
        return config.model_dump(mode="json")
    try:
        return AgentConfig.model_validate(dict(config)).model_dump(mode="json")
    except ValueError:
        return dict(config)


def summarize_config_diff(
    old: AgentConfig | Mapping[str, Any],
    new: AgentConfig | Mapping[str, Any],
    registry: Registry | None = None,
) -> list[str]:
    """두 설정의 차이를 한국어 문장 목록으로. 바뀐 것이 없으면 빈 목록."""
    registry = BLOCK_REGISTRY if registry is None else registry
    before, after = _normalize(old), _normalize(new)
    lines: list[str] = []
    if before.get("name") != after.get("name"):
        lines.append(f"이름: {before.get('name')} → {after.get('name')}")
    lines += _trigger_lines(before.get("triggers", []), after.get("triggers", []))
    lines += _spec_lines(before.get("steps", []), after.get("steps", []), registry, output=False)
    lines += _spec_lines(before.get("outputs", []), after.get("outputs", []), registry, output=True)
    lines += _collection_lines(before.get("collections", []), after.get("collections", []))
    return lines
