"""Asia/Seoul 달력 기준으로 거래를 집계한다. 기간 끝 날짜는 포함하지 않는다."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.block import SEOUL
from app.models import Transaction
from app.schemas.reports import CategoryAmount, DailyAmount, MerchantAmount

UNCATEGORIZED = "미분류"


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    def dates(self) -> list[date]:
        return [self.start + timedelta(days=i) for i in range((self.end - self.start).days)]

    def utc_bounds(self) -> tuple[datetime, datetime]:
        return (
            datetime.combine(self.start, time.min, SEOUL).astimezone(UTC),
            datetime.combine(self.end, time.min, SEOUL).astimezone(UTC),
        )


def week_period(day: date) -> Period:
    start = day - timedelta(days=day.weekday())
    return Period(start, start + timedelta(days=7))


def month_period(day: date) -> Period:
    start = day.replace(day=1)
    end = (start + timedelta(days=31)).replace(day=1)
    return Period(start, end)


def previous_period(period: Period, *, monthly: bool) -> Period:
    last_day = period.start - timedelta(days=1)
    return month_period(last_day) if monthly else week_period(last_day)


def category_name(category: str | None) -> str:
    return category or UNCATEGORIZED


class CategoryDetail(CategoryAmount):
    share_percent: int
    previous_amount: int | None
    change_amount: int | None
    change_percent: int | None


class Expense(BaseModel):
    transaction_id: int
    date: date
    merchant: str
    category: str
    amount: int


class WeekdayAverage(BaseModel):
    weekday: int  # 월요일 0 ~ 일요일 6
    average_amount: int


class SpendingSummary(BaseModel):
    total_spent: int
    transaction_count: int
    daily_average: int
    by_category: list[CategoryDetail]
    daily: list[DailyAmount]
    top_merchants: list[MerchantAmount]
    largest_expenses: list[Expense]
    weekday_averages: list[WeekdayAverage]
    previous_total_spent: int | None


class TransactionRow(NamedTuple):
    id: int
    occurred_at: datetime
    amount: int
    merchant: str
    category: str | None


@dataclass
class GroupTotal:
    amount: int = 0
    count: int = 0

    def add(self, amount: int) -> None:
        self.amount += amount
        self.count += 1


@dataclass
class PeriodTotals:
    amounts_by_day: Counter[date] = field(default_factory=Counter)
    categories: dict[str, GroupTotal] = field(default_factory=dict)
    merchants: dict[str, GroupTotal] = field(default_factory=dict)
    expenses: list[Expense] = field(default_factory=list)
    count: int = 0

    def add(self, row: TransactionRow, day: date) -> None:
        category = category_name(row.category)
        self.count += 1
        self.amounts_by_day[day] += row.amount
        self.categories.setdefault(category, GroupTotal()).add(row.amount)
        self.merchants.setdefault(row.merchant, GroupTotal()).add(row.amount)
        if row.amount > 0:
            self.expenses.append(
                Expense(
                    transaction_id=row.id,
                    date=day,
                    merchant=row.merchant,
                    category=category,
                    amount=row.amount,
                )
            )


def _category_details(
    current: dict[str, GroupTotal], previous: Counter[str] | None, total: int
) -> list[CategoryDetail]:
    details = []
    for category in current.keys() | (previous.keys() if previous is not None else set()):
        group = current.get(category, GroupTotal())
        before = previous[category] if previous is not None else None
        change = group.amount - before if before is not None else None
        details.append(
            CategoryDetail(
                category=category,
                amount=group.amount,
                count=group.count,
                share_percent=group.amount * 100 // total if total else 0,
                previous_amount=before,
                change_amount=change,
                change_percent=change * 100 // before if before and before > 0 else None,
            )
        )
    return sorted(details, key=lambda item: (-item.amount, item.category))


def summarize_spending(
    db: Session, *, user_id: int, period: Period, previous: Period | None
) -> SpendingSummary:
    start, end = period.utc_bounds()
    query_start = previous.utc_bounds()[0] if previous is not None else start
    rows = db.execute(
        select(
            Transaction.id,
            Transaction.occurred_at,
            Transaction.amount,
            Transaction.merchant,
            Transaction.category,
        ).where(
            Transaction.user_id == user_id,
            Transaction.occurred_at >= query_start,
            Transaction.occurred_at < end,
        )
    )
    current = PeriodTotals()
    prior_amounts: Counter[str] | None = Counter() if previous is not None else None
    for result in rows:
        row = TransactionRow(*result)
        day = row.occurred_at.astimezone(SEOUL).date()
        if day >= period.start:
            current.add(row, day)
        elif previous is not None and day < previous.end and prior_amounts is not None:
            prior_amounts[category_name(row.category)] += row.amount

    days = period.dates()
    daily = [DailyAmount(date=day, amount=current.amounts_by_day[day]) for day in days]
    total = sum(item.amount for item in daily)
    weekday_amounts: Counter[int] = Counter()
    weekday_counts: Counter[int] = Counter()
    for item in daily:
        weekday = item.date.weekday()
        weekday_amounts[weekday] += item.amount
        weekday_counts[weekday] += 1

    return SpendingSummary(
        total_spent=total,
        transaction_count=current.count,
        daily_average=total // len(days),
        daily=daily,
        by_category=_category_details(current.categories, prior_amounts, total),
        top_merchants=sorted(
            (
                MerchantAmount(merchant=name, amount=group.amount, count=group.count)
                for name, group in current.merchants.items()
                if group.amount > 0
            ),
            key=lambda item: (-item.amount, item.merchant),
        )[:5],
        largest_expenses=sorted(
            current.expenses, key=lambda item: (-item.amount, item.transaction_id)
        )[:3],
        weekday_averages=[
            WeekdayAverage(
                weekday=day,
                average_amount=weekday_amounts[day] // weekday_counts[day]
                if weekday_counts[day]
                else 0,
            )
            for day in range(7)
        ],
        previous_total_spent=sum(prior_amounts.values()) if prior_amounts is not None else None,
    )
