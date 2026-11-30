import re
from datetime import UTC, datetime
from hashlib import sha256
from unicodedata import normalize

from app.engine.block import SEOUL
from app.models import TransactionSource
from app.schemas.data import TransactionCandidate

CLOCK = r"(?P<hour>[0-9]{1,2}):(?P<minute>[0-9]{2})(?::(?P<second>[0-9]{2}))?"
DATE = (
    r"(?<![0-9])(?:(?P<year>[0-9]{4}|[0-9]{2})[./-])?"
    r"(?P<month>[0-9]{1,2})[./-](?P<day>[0-9]{1,2})\.?(?![0-9])"
)
DATE_TIME = re.compile(rf"{DATE}(?:[ T]+(?:\([월화수목금토일]\)\s*)?{CLOCK})?")
CANCELLATION = re.compile(r"취소|환불|반품")


def clean(value: str) -> str:
    return normalize("NFKC", value).strip()


def local_datetime(match: re.Match[str], now: datetime) -> datetime:
    parts = match.groupdict()
    month, day = int(parts["month"]), int(parts["day"])
    clock = [int(parts.get(name) or "0") for name in ("hour", "minute", "second")]
    year = parts["year"]
    if year:
        full_year = int(year) + (2000 if len(year) == 2 else 0)
        return datetime(full_year, month, day, *clock, tzinfo=SEOUL).astimezone(UTC)

    today = now.astimezone(SEOUL).date()
    # 최근에 발생한 날짜를 사용한다. 2월 29일이면 직전 윤년까지 확인한다.
    for candidate_year in range(today.year, max(0, today.year - 8), -1):
        try:
            candidate = datetime(candidate_year, month, day, *clock, tzinfo=SEOUL)
        except ValueError:
            continue
        if candidate.date() <= today:
            return candidate.astimezone(UTC)
    raise ValueError("거래 날짜가 올바르지 않습니다.")


def transaction(
    occurred_at: datetime,
    amount: int,
    merchant: str,
    source: TransactionSource,
    payment_method: str | None,
    memo: str | None = None,
) -> TransactionCandidate:
    occurred_at = occurred_at.astimezone(UTC)
    merchant = " ".join(merchant.split())
    normalized_merchant = "".join(clean(merchant).casefold().split())
    minute = occurred_at.replace(second=0, microsecond=0).isoformat(timespec="minutes")
    return TransactionCandidate(
        occurred_at=occurred_at,
        amount=amount,
        merchant=merchant,
        source=source,
        payment_method=payment_method,
        memo=memo,
        dedup_hash=sha256(f"{minute}|{amount}|{normalized_merchant}".encode()).hexdigest(),
    )
