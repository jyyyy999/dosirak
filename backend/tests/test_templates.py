import pytest

from app.blocks import load_blocks
from app.engine.block import (
    BLOCK_REGISTRY,
    AgentConfigError,
    DataChangedTrigger,
    ManualInputTrigger,
    ScheduleTrigger,
    validate_agent_config,
)
from app.templates import list_template_keys, load_template


def test_expected_templates_exist() -> None:
    assert {"ledger", "class_alarm"} <= set(list_template_keys())


@pytest.mark.parametrize("key", list_template_keys())
def test_template_passes_structural_validation(key: str) -> None:
    validate_agent_config(load_template(key), require_registered=False)


@pytest.mark.parametrize("key", list_template_keys())
def test_template_strict_errors_only_for_unregistered_blocks(key: str) -> None:
    """등록된 블록은 config까지 통과해야 한다. 미구현 블록만 오류로 허용한다."""
    load_blocks()
    raw = load_template(key)
    used = [s["block"] for s in raw["steps"]] + [o["block"] for o in raw["outputs"]]
    missing = [name for name in used if name not in BLOCK_REGISTRY]
    try:
        validate_agent_config(raw)
    except AgentConfigError as exc:
        assert len(exc.errors) == len(missing), exc.errors
        assert all("등록되지 않은 블록" in error for error in exc.errors), exc.errors
    else:
        assert missing == []


def test_ledger_template_shape() -> None:
    config = validate_agent_config(load_template("ledger"), require_registered=False)
    assert [s.block for s in config.steps] == [
        "sms_parse",
        "csv_parse",
        "receipt_extract",
        "categorize",
        "save_transactions",
    ]
    assert isinstance(config.triggers[0], ManualInputTrigger)
    outputs = {o.block: o for o in config.outputs}
    assert outputs["weekly_report"].trigger == ScheduleTrigger(cron="0 21 * * sun")
    assert outputs["budget_alert"].trigger is None


def test_class_alarm_template_shape() -> None:
    config = validate_agent_config(load_template("class_alarm"), require_registered=False)
    assert [s.block for s in config.steps] == ["schedule_plan"]
    entities = {t.entity for t in config.triggers if isinstance(t, DataChangedTrigger)}
    assert entities == {"courses", "assignments"}
    schedules = [t for t in config.triggers if isinstance(t, ScheduleTrigger)]
    assert [t.cron for t in schedules] == ["5 0 * * *"]


def test_load_template_returns_copy() -> None:
    first = load_template("ledger")
    first["name"] = "changed"
    assert load_template("ledger")["name"] == "가계부"


def test_unknown_template() -> None:
    with pytest.raises(KeyError):
        load_template("nope")


def test_weekly_report_fires_sunday_21_seoul() -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apscheduler.triggers.cron import CronTrigger

    seoul = ZoneInfo("Asia/Seoul")
    config = validate_agent_config(load_template("ledger"), require_registered=False)
    trigger = next(o.trigger for o in config.outputs if o.block == "weekly_report")
    assert trigger is not None
    cron = CronTrigger.from_crontab(trigger.cron, timezone=seoul)
    # 2026-12-01은 화요일 → 다음 실행은 2026-12-06(일) 21:00 KST
    fire = cron.get_next_fire_time(None, datetime(2026, 12, 1, 9, 0, tzinfo=seoul))
    assert fire == datetime(2026, 12, 6, 21, 0, tzinfo=seoul)
    assert fire.weekday() == 6
