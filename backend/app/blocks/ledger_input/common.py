import hashlib
import re
from datetime import UTC, datetime
from unicodedata import normalize

from app.blocks.ledger_ai.common import compute_dedup_hash, normalize_text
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


class ParsedCandidate(TransactionCandidate):
    """입력 블록이 만든 후보. 일시·금액을 문자에서 읽지 못해 추정했는지 함께 표시한다.

    TODO(w3): 공용 TransactionCandidate(schemas/data.py)에 두 필드를 올려 달라고 PR 본문
    "인터페이스 변경 요청"에 적었다. 반영되면 이 하위 클래스는 없앤다.
    """

    occurred_at_estimated: bool = False
    amount_estimated: bool = False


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


def estimated_date_hash(occurred_at: datetime, amount: int, merchant: str) -> str:
    """일시를 추정한 후보의 중복 판정용 해시: 분 대신 날짜(Asia/Seoul) + 금액 + 정규화 가맹점.

    붙여넣은 시각은 매번 달라서 분 단위 해시로는 같은 문자를 다시 넣어도 중복이 잡히지 않는다.
    """
    key = "|".join(
        [occurred_at.astimezone(SEOUL).date().isoformat(), str(amount), normalize_text(merchant)]
    )
    return hashlib.sha256(key.encode()).hexdigest()


def _estimate_reason(occurred_at_estimated: bool, amount_estimated: bool) -> str | None:
    if occurred_at_estimated and amount_estimated:
        return "시각과 금액을 추정했어요"
    if occurred_at_estimated:
        return "시각을 추정했어요"
    if amount_estimated:
        return "금액을 추정했어요"
    return None


def transaction(
    occurred_at: datetime,
    amount: int,
    merchant: str,
    source: TransactionSource,
    payment_method: str | None,
    memo: str | None = None,
    *,
    occurred_at_estimated: bool = False,
    amount_estimated: bool = False,
) -> ParsedCandidate:
    occurred_at = occurred_at.astimezone(UTC)
    merchant = " ".join(merchant.split())
    candidate = ParsedCandidate(
        occurred_at=occurred_at,
        amount=amount,
        merchant=merchant,
        source=source,
        payment_method=payment_method,
        memo=memo,
        occurred_at_estimated=occurred_at_estimated,
        amount_estimated=amount_estimated,
        # 추정값은 자동 저장하지 않고 사용자가 확인하도록 pending으로 보낸다.
        pending_reason=_estimate_reason(occurred_at_estimated, amount_estimated),
    )
    candidate.dedup_hash = (
        estimated_date_hash(occurred_at, amount, merchant)
        if occurred_at_estimated
        else compute_dedup_hash(candidate)
    )
    return candidate
