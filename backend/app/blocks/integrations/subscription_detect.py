"""구독(매월 반복 결제) 감지. DB·현재 시각을 직접 읽지 않는 순수 함수만 둔다.

규칙
- 같은 가맹점(공백·기호·대소문자 무시)에서 비슷한 금액(기본 ±10%)이 약 한 달 간격(20~40일)으로
  min_occurrences번(기본 3번) 이상 이어지면 구독이다. 금액은 가장 최근 결제 기준으로 비교한다.
- 같은 금액대가 20일보다 자주 결제되는 가맹점(카페 등)은 구독이 아니다.
- 마지막 결제가 active_within_days(기본 45일)보다 오래되면 해지한 것으로 보고 뺀다.
- 취소(음수)는 같은 가맹점·같은 금액의 가장 가까운 결제를 지운다.
- 같은 가맹점에 금액대가 다른 구독이 여럿이면(예: 애플 iCloud·Music) 각각 따로 잡는다.
- 날짜(결제일·다음 결제 예정일)는 Asia/Seoul 기준이다. 결제일이 31일이면 짧은 달은 말일이다.
"""

import calendar
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

from app.engine.block import SEOUL

MIN_GAP_DAYS = 20
MAX_GAP_DAYS = 40

_IGNORED = re.compile(r"[\s\-_·.,()\[\]/*#&'\"]+")


@dataclass(frozen=True)
class Charge:
    id: int
    occurred_at: datetime  # UTC aware
    amount: int  # 원. 결제 양수, 취소 음수
    merchant: str


@dataclass(frozen=True)
class DetectedSubscription:
    key: str  # 정규화한 가맹점 이름
    service: str  # 화면에 보일 이름(가장 최근 결제의 가맹점명)
    amount: int  # 가장 최근 결제 금액(원)
    billing_day: int  # 1~31 (최근 결제의 서울 날짜)
    last_charged_on: date
    next_payment_on: date
    occurrences: int
    charge_ids: tuple[int, ...]


def normalize_merchant(name: str) -> str:
    return _IGNORED.sub("", name).casefold()


def billing_date(year: int, month: int, day: int) -> date:
    """그 달의 결제일. 말일보다 크면 말일."""
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def add_month(on: date, day: int) -> date:
    year, month = (on.year + 1, 1) if on.month == 12 else (on.year, on.month + 1)
    return billing_date(year, month, day)


def next_payment(last: date, day: int, today: date) -> date:
    """마지막 결제 다음 달 결제일. 이미 지났으면(결제가 늦거나 빠졌음) 오늘 이후로 민다."""
    upcoming = add_month(last, day)
    while upcoming < today:
        upcoming = add_month(upcoming, day)
    return upcoming


def _seoul_date(moment: datetime) -> date:
    return moment.astimezone(SEOUL).date()


def billing_day_of(chain: list[Charge]) -> int:
    """묶음에서 가장 많이 나온 결제일(같으면 최근 것). 주말이라 하루 밀린 결제에 흔들리지 않게."""
    days = [_seoul_date(c.occurred_at).day for c in chain]  # 최신 순
    return max(days, key=lambda d: (days.count(d), -days.index(d)))


def _similar(amount: int, reference: int, tolerance: float) -> bool:
    return abs(amount - reference) <= reference * tolerance


def _without_refunds(charges: list[Charge]) -> list[Charge]:
    """취소(음수)마다 같은 금액의 가장 가까운 결제를 지운다."""
    positives = [c for c in charges if c.amount > 0]
    for refund in (c for c in charges if c.amount < 0):
        matches = [c for c in positives if c.amount == -refund.amount]
        if matches:
            nearest = min(matches, key=lambda c: abs(c.occurred_at - refund.occurred_at))
            positives.remove(nearest)
    return positives


def _chains(charges: list[Charge], tolerance: float) -> Iterable[tuple[list[Charge], bool]]:
    """최신 결제부터 비슷한 금액을 한 달 간격으로 거슬러 올라가며 묶는다. (묶음, 규칙적인지)."""
    remaining = sorted(charges, key=lambda c: (c.occurred_at, c.id), reverse=True)
    while remaining:
        latest = remaining[0]
        similar = [c for c in remaining if _similar(c.amount, latest.amount, tolerance)]
        chain = [latest]
        regular = True
        for candidate in similar[1:]:
            gap = (_seoul_date(chain[-1].occurred_at) - _seoul_date(candidate.occurred_at)).days
            if gap < MIN_GAP_DAYS:
                regular = False  # 한 달에 여러 번: 구독이 아니라 자주 가는 가게
                break
            if gap > MAX_GAP_DAYS:
                break
            chain.append(candidate)
        # 같은 금액대는 이 묶음에서 한꺼번에 소비한다(불규칙하면 다시 묶지 않는다).
        used = {id(c) for c in (similar if not regular else chain)}
        remaining = [c for c in remaining if id(c) not in used]
        yield chain, regular


def detect_subscriptions(
    charges: Iterable[Charge],
    *,
    today: date,
    min_occurrences: int = 3,
    tolerance_percent: int = 10,
    active_within_days: int = 45,
) -> list[DetectedSubscription]:
    """거래 목록에서 구독을 찾는다. 금액 큰 순, 같으면 이름 순."""
    tolerance = tolerance_percent / 100
    by_merchant: dict[str, list[Charge]] = {}
    for charge in charges:
        key = normalize_merchant(charge.merchant)
        if key:
            by_merchant.setdefault(key, []).append(charge)

    found: list[DetectedSubscription] = []
    for merchant_key, group in by_merchant.items():
        for chain, regular in _chains(_without_refunds(group), tolerance):
            if not regular or len(chain) < min_occurrences:
                continue
            latest = chain[0]
            last_on = _seoul_date(latest.occurred_at)
            if (today - last_on).days > active_within_days:
                continue
            day = billing_day_of(chain)
            found.append(
                DetectedSubscription(
                    key=merchant_key,
                    service=latest.merchant.strip(),
                    amount=latest.amount,
                    billing_day=day,
                    last_charged_on=last_on,
                    next_payment_on=next_payment(last_on, day, today),
                    occurrences=len(chain),
                    charge_ids=tuple(c.id for c in chain),
                )
            )
    return sorted(found, key=lambda s: (-s.amount, s.service))
