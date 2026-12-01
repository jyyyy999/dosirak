"""ledger_ai 블록이 함께 쓰는 순수 함수: 후보 변환, 정규화, 중복 해시, 필수값 검사."""

import hashlib
import re
import unicodedata
from collections.abc import Iterable
from datetime import UTC
from typing import Any

from app.schemas.data import TransactionCandidate

# 분류하지 못했을 때 쓰는 카테고리. config.categories에 없어도 항상 쓸 수 있다.
FALLBACK_CATEGORY = "기타"

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """가맹점명 비교용 정규화: 전각→반각(NFKC), 대소문자 무시, 공백 제거."""
    return _WHITESPACE_RE.sub("", unicodedata.normalize("NFKC", text).casefold())


def coerce_candidates(raw: Iterable[Any] | None) -> list[TransactionCandidate]:
    """data의 목록 값을 TransactionCandidate 목록으로 바꾼다(인스턴스·dict 모두 허용)."""
    return [TransactionCandidate.model_validate(item) for item in raw or []]


def compute_dedup_hash(candidate: TransactionCandidate) -> str:
    """중복 판정용 해시(sha256 hex 64자).

    같은 결제가 문자·명세서·영수증으로 따로 들어와도 같은 해시가 되도록 출처(source)와
    결제수단은 넣지 않는다. 시각은 UTC 분 단위, 가맹점은 정규화한 값을 쓴다.
    같은 분에 같은 가맹점에서 같은 금액을 두 번 결제한 건은 중복으로 본다(MVP 한계).
    """
    return _hash_at_precision(candidate, "minutes")


def _hash_at_precision(candidate: TransactionCandidate, precision: str) -> str:
    minute = candidate.occurred_at.astimezone(UTC).replace(second=0, microsecond=0)
    key = "|".join(
        [
            minute.isoformat(timespec=precision),
            str(candidate.amount),
            normalize_text(candidate.merchant),
        ]
    )
    return hashlib.sha256(key.encode()).hexdigest()


def candidate_hashes(candidate: TransactionCandidate) -> tuple[str, ...]:
    """첫 값으로 저장한다. 예전 영수증은 같은 분을 초(:00)까지 적어 해시했다."""
    current = compute_dedup_hash(candidate)
    legacy = _hash_at_precision(candidate, "seconds")
    if candidate.dedup_hash == legacy:
        return legacy, current
    if candidate.dedup_hash and candidate.dedup_hash != current:
        # 확인 화면에서 일시·금액 등을 고쳤으면 원래 후보의 식별자를 유지한다.
        return (candidate.dedup_hash,)
    return current, legacy


def missing_required(candidate: TransactionCandidate) -> str | None:
    """저장에 꼭 필요한 값이 없으면 사용자에게 보일 한국어 이유를, 괜찮으면 None을 돌려준다."""
    if not candidate.merchant.strip():
        return "가맹점을 확인해 주세요"
    if candidate.amount == 0:
        return "금액을 확인해 주세요"
    return None
