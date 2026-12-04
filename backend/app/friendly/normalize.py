"""문장 화면이 보낸 설정의 가상 빈칸(요일·시각)을 cron으로 다시 합친다.

문장 API는 cron 대신 `.../times`, `.../weekdays` 경로의 빈칸을 준다(app.friendly.sentence).
모바일은 그 경로에 값을 써 넣은 설정을 그대로 보내므로,
검사·저장·미리보기 전에 여기서 cron으로 바꾼다.
- 트리거: 시마다 분이 다르면 cron 여러 줄이 필요해 트리거를 여러 개로 나눈다.
- 반복 알림 규칙(recurring_reminder schedules): 같은 이유로 규칙을 여러 개로 나눈다.
- 예약 출력(outputs[].trigger): 한 개만 둘 수 있어 cron 한 줄로 합칠 수 없으면 거절한다.
"""

import copy
from collections.abc import Callable
from typing import Any

from app.friendly.cron import CronSlots, CronTextError, cron_to_slots, slots_to_crons

VIRTUAL_KEYS = ("times", "weekdays")


class FriendlyConfigError(ValueError):
    """가상 빈칸을 cron으로 바꿀 수 없음. path는 'triggers[0].times' 형식, message는 한국어."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(message)
        self.path = path
        self.message = message


def _crons(item: dict[str, Any], path: str) -> list[str]:
    base = cron_to_slots(str(item.get("cron", ""))) or CronSlots(["09:00"], [])
    times = item.pop("times", base.times)
    weekdays = item.pop("weekdays", base.weekdays)
    if weekdays is None:
        weekdays = []
    if not isinstance(times, list) or not isinstance(weekdays, list):
        raise FriendlyConfigError(f"{path}.times", "요일과 시각을 다시 골라 주세요.")
    try:
        return slots_to_crons([str(t) for t in times], [str(d) for d in weekdays])
    except CronTextError as exc:
        key = "weekdays" if "요일" in str(exc) else "times"
        raise FriendlyConfigError(f"{path}.{key}", str(exc)) from None


def _virtual(item: Any, *, cron_required: bool) -> bool:
    if not isinstance(item, dict) or not any(k in item for k in VIRTUAL_KEYS):
        return False
    return isinstance(item.get("cron"), str) or not cron_required


def _split(items: list[Any], path: str, is_virtual: Callable[[Any], bool]) -> list[Any]:
    result: list[Any] = []
    for i, item in enumerate(items):
        if not is_virtual(item):
            result.append(item)
            continue
        for cron in _crons(item, f"{path}[{i}]"):
            result.append({**item, "cron": cron})
    return result


def expand_friendly(raw: dict[str, Any]) -> dict[str, Any]:
    """가상 빈칸을 cron으로 합친 새 설정 dict. 가상 빈칸이 없으면 같은 내용 그대로.

    Raises:
        FriendlyConfigError: 시각이 비었거나 형식이 틀렸거나, 예약 출력을 cron 한 줄로 합칠 수 없음.
    """
    config = copy.deepcopy(raw)
    triggers = config.get("triggers")
    if isinstance(triggers, list):
        config["triggers"] = _split(
            triggers,
            "triggers",
            lambda t: (
                isinstance(t, dict)
                and t.get("type") == "schedule"
                and _virtual(t, cron_required=False)
            ),
        )
    for section in ("steps", "outputs"):
        specs = config.get(section)
        if not isinstance(specs, list):
            continue
        for i, spec in enumerate(specs):
            if not isinstance(spec, dict):
                continue
            trigger = spec.get("trigger")
            if _virtual(trigger, cron_required=False):
                path = f"{section}[{i}].trigger"
                crons = _crons(trigger, path)
                if len(crons) != 1:
                    raise FriendlyConfigError(
                        f"{path}.times", "예약 실행은 시마다 분이 같은 시각만 함께 정할 수 있어요."
                    )
                trigger["cron"] = crons[0]
            options = spec.get("config")
            if spec.get("block") == "recurring_reminder" and isinstance(options, dict):
                schedules = options.get("schedules")
                if isinstance(schedules, list):
                    options["schedules"] = _split(
                        schedules,
                        f"{section}[{i}].config.schedules",
                        lambda s: _virtual(s, cron_required=True),
                    )
    return config
