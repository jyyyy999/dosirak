"""반찬 전체의 서울 날짜 실행 범위. 시작일과 종료일을 모두 포함한다."""

from collections.abc import Mapping
from contextvars import ContextVar
from datetime import date, datetime, time, timedelta
from typing import Any

from apscheduler.triggers.base import BaseTrigger
from apscheduler.triggers.cron import CronTrigger
from pydantic import Field, model_validator

from app.engine.block import SEOUL, EmptyConfig
from app.schemas.data import NotificationPlanItem


class ActivePeriodConfig(EmptyConfig):
    active_from: str = Field(title="시작일", pattern=r"^\d{4}-\d{2}-\d{2}$")
    active_until: str = Field(title="종료일", pattern=r"^\d{4}-\d{2}-\d{2}$")
    yearly: bool = Field(default=False, title="매년 이 기간")

    @model_validator(mode="after")
    def check_dates(self) -> "ActivePeriodConfig":
        start = date.fromisoformat(self.active_from)
        end = date.fromisoformat(self.active_until)
        if not self.yearly and end < start:
            raise ValueError("종료일은 시작일보다 빠를 수 없습니다.")
        return self

    def next_start(self, day: date) -> date | None:
        """범위 밖 날짜 다음에 열릴 수 있는 첫날."""
        start = date.fromisoformat(self.active_from)
        if not self.yearly:
            return start if day < start else None
        year = day.year + ((day.month, day.day) >= (start.month, start.day))
        if year > date.max.year:
            return None
        # 평년의 2/29 시작은 3/1부터 검사한다.
        return date(year, start.month, 1) + timedelta(days=start.day - 1)

    def contains(self, day: date) -> bool:
        if not self.yearly:
            return self.active_from <= day.isoformat() <= self.active_until
        start, end, on = self.active_from[5:], self.active_until[5:], day.isoformat()[5:]
        return start <= on <= end if start <= end else on >= start or on <= end


type Periods = tuple[ActivePeriodConfig, ...]
run_periods: ContextVar[Periods] = ContextVar("run_periods", default=())


def periods_for(raw: Mapping[str, Any]) -> Periods:
    return tuple(
        ActivePeriodConfig.model_validate(step["config"])
        for step in [*raw.get("steps", []), *raw.get("outputs", [])]
        if step.get("block") == "active_period"
    )


def active_at(periods: Periods, at: datetime) -> bool:
    return all(period.contains(at.astimezone(SEOUL).date()) for period in periods)


def active_items(items: list[NotificationPlanItem]) -> list[NotificationPlanItem]:
    return [item for item in items if active_at(run_periods.get(), item.fire_at)]


class PeriodCron(BaseTrigger):
    def __init__(self, cron: CronTrigger, periods: Periods) -> None:
        self.cron = cron
        self.periods = periods

    def get_next_fire_time(
        self, previous_fire_time: datetime | None, now: datetime
    ) -> datetime | None:
        at = self.cron.get_next_fire_time(previous_fire_time, now)
        # 요일과 윤년 조합은 400년을 주기로 반복된다. 멀리 있는 고정 시작일도 포함한다.
        first_year = max((int(p.active_from[:4]) for p in self.periods if not p.yearly), default=0)
        last_year = max(at.year, first_year) + 400 if at else 0
        while at and at.year <= last_year:
            day = at.astimezone(SEOUL).date()
            closed = [p for p in self.periods if not p.contains(day)]
            if not closed:
                return at
            starts = [p.next_start(day) for p in closed]
            if any(start is None for start in starts):
                break
            next_day = max(start for start in starts if start is not None)
            at = self.cron.get_next_fire_time(None, datetime.combine(next_day, time(), SEOUL))
        return None
