"""cron ↔ 사람이 읽는 시간 표현, 가상 빈칸 → cron 합치기."""

import pytest

from app.engine.block import AgentConfig
from app.friendly.cron import (
    CUSTOM_LABEL,
    CronSlots,
    CronTextError,
    cron_to_slots,
    describe_cron,
    parse_schedule_text,
    slots_to_crons,
)
from app.friendly.normalize import FriendlyConfigError, expand_friendly


@pytest.mark.parametrize(
    ("cron", "text"),
    [
        ("0 8 * * *", "매일 08:00"),
        ("0 21 * * mon-fri", "평일 21:00"),
        ("0 8 * * mon", "매주 월요일 08:00"),
        ("30 10 * * sat,sun", "주말 10:30"),
        ("0 8,21 * * mon,wed", "매주 월·수요일 08:00, 21:00"),
        ("5 0 * * *", "매일 00:05"),
    ],
)
def test_cron_text_round_trip(cron: str, text: str) -> None:
    assert describe_cron(cron) == text
    assert parse_schedule_text(text) == cron
    assert describe_cron(parse_schedule_text(text)) == text


def test_weekday_without_suffix_is_still_read() -> None:
    assert parse_schedule_text("매주 월·수 08:00") == "0 8 * * mon,wed"


@pytest.mark.parametrize("cron", ["0 9 1 * *", "*/10 * * * *", "0 9 * 3 *", "0 9-18 * * *"])
def test_unreadable_cron_is_custom(cron: str) -> None:
    assert cron_to_slots(cron) is None
    assert describe_cron(cron) == CUSTOM_LABEL


def test_weekday_ranges_and_all_days() -> None:
    assert cron_to_slots("0 7 * * mon-wed,fri") == CronSlots(
        ["07:00"], ["mon", "tue", "wed", "fri"]
    )
    assert cron_to_slots("0 7 * * mon-sun") == CronSlots(["07:00"], [])
    assert slots_to_crons(["07:00"], ["mon", "tue", "wed", "fri"]) == ["0 7 * * mon-wed,fri"]
    assert slots_to_crons(["07:00"], list("x" * 0)) == ["0 7 * * *"]


def test_times_with_different_minutes_split_into_crons() -> None:
    assert slots_to_crons(["08:00", "21:30", "12:00"], []) == ["0 8,12 * * *", "30 21 * * *"]


@pytest.mark.parametrize(
    "text", ["가끔 08:00", "매일", "매일 25:00", "매주 월 08:00, 09:30", "매주 월욜 08:00"]
)
def test_bad_text_is_rejected(text: str) -> None:
    with pytest.raises(CronTextError):
        parse_schedule_text(text)


def _config(**extra: object) -> dict[str, object]:
    return {"name": "알림", **extra}


def test_expand_trigger_and_split_minutes() -> None:
    raw = _config(
        triggers=[
            {"type": "manual_input"},
            {"type": "schedule", "cron": "0 8 * * *", "times": ["09:00", "18:30"]},
        ]
    )
    expanded = expand_friendly(raw)
    assert expanded["triggers"] == [
        {"type": "manual_input"},
        {"type": "schedule", "cron": "0 9 * * *"},
        {"type": "schedule", "cron": "30 18 * * *"},
    ]
    assert "times" in raw["triggers"][1]  # type: ignore[index]  # 원본은 그대로
    AgentConfig.model_validate(expanded)


def test_expand_keeps_untouched_config() -> None:
    raw = _config(triggers=[{"type": "schedule", "cron": "0 9 1 * *"}])
    assert expand_friendly(raw) == raw


def test_expand_weekdays_only_keeps_times() -> None:
    raw = _config(
        outputs=[
            {
                "block": "digest_report",
                "config": {},
                "trigger": {"type": "schedule", "cron": "0 21 * * sun", "weekdays": ["sat"]},
            }
        ]
    )
    assert expand_friendly(raw)["outputs"][0]["trigger"] == {
        "type": "schedule",
        "cron": "0 21 * * sat",
    }


def test_expand_output_trigger_needs_one_cron() -> None:
    raw = _config(
        outputs=[
            {
                "block": "digest_report",
                "config": {},
                "trigger": {
                    "type": "schedule",
                    "cron": "0 21 * * *",
                    "times": ["08:00", "08:30", "21:00"],
                },
            }
        ]
    )
    with pytest.raises(FriendlyConfigError) as error:
        expand_friendly(raw)
    assert error.value.path == "outputs[0].trigger.times"


def test_expand_empty_times() -> None:
    raw = _config(triggers=[{"type": "schedule", "cron": "0 8 * * *", "times": []}])
    with pytest.raises(FriendlyConfigError) as error:
        expand_friendly(raw)
    assert error.value.path == "triggers[0].times"
    assert error.value.message == "시각을 하나 이상 골라 주세요."


def test_expand_reminder_schedules() -> None:
    schedules = [
        {"time": "08:00", "weekdays": ["mon"], "title": "물"},
        {
            "cron": "0 9 * * *",
            "times": ["09:00", "21:30"],
            "weekdays": ["sat", "sun"],
            "title": "약",
        },
    ]
    raw = _config(steps=[{"block": "recurring_reminder", "config": {"schedules": schedules}}])
    assert expand_friendly(raw)["steps"][0]["config"]["schedules"] == [
        {"time": "08:00", "weekdays": ["mon"], "title": "물"},
        {"cron": "0 9 * * sat,sun", "title": "약"},
        {"cron": "30 21 * * sat,sun", "title": "약"},
    ]
