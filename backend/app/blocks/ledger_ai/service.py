"""ledger_ai 서비스 함수. 블록과 라우터(W8 통합)가 함께 쓴다.

- save_candidates: 거래 후보를 저장한다(dedup_hash 중복은 건너뜀). save_transactions 블록과
  POST /transactions/confirm이 같은 로직을 쓰도록 여기에 둔다.
- confirm_pending: 실행 결과의 pending 후보를 dedup_hash로 찾아 저장한다.
- learn_category_rule: 사용자가 고친 카테고리를 CategoryRule로 배운다.

모든 조회·수정은 user_id로 범위를 제한한다. 함수는 flush까지만 하고 commit은 호출한 쪽이 한다.

TODO(w8): routers/transactions.py는 담당 밖이라 아직 501이다. 통합 단계에서 연결한다.
- POST /transactions/confirm → save_candidates(db, user.id, body.candidates)
  (요청이 후보 전체를 받으므로 사용자가 고친 값 그대로 저장된다. dedup_hash가 없으면 계산한다.)
  저장 뒤 engine.emit_data_changed(user.id, "transactions")는 라우터가 부른다
  (블록 안에서 부르면 실행 안에서 다른 실행이 시작되므로 부르지 않는다).
- PATCH /transactions/{id}에서 category가 바뀌면
  learn_category_rule(db, user.id, merchant, category)
- confirm_pending은 id(dedup_hash)만 받는 간단한 확정용이다. 필요하면 별도 엔드포인트로 노출한다.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks.ledger_ai.common import compute_dedup_hash, missing_required, normalize_text
from app.models import Agent, AgentRun, CategoryRule, Transaction
from app.schemas.data import DataKey, TransactionCandidate

# IN 조건 하나에 넣는 해시 수. SQLite 변수 개수 제한(구버전 999)을 피한다.
_HASH_CHUNK = 500
# confirm_pending이 pending을 찾아볼 최근 실행 수.
_PENDING_LOOKBACK_RUNS = 200
# DB 컬럼 길이(models.py). PostgreSQL은 넘으면 오류가 나서 미리 자른다.
_MERCHANT_MAX = 200
_CATEGORY_MAX = 50
_PAYMENT_METHOD_MAX = 100
_KEYWORD_MAX = 100


class InvalidCandidate(ValueError):
    """저장할 수 없는 후보(가맹점·금액 누락 등). 메시지는 사용자에게 보일 한국어."""


@dataclass
class SaveResult:
    saved: list[Transaction] = field(default_factory=list)
    skipped_duplicates: int = 0


@dataclass
class ConfirmResult(SaveResult):
    not_found: list[str] = field(default_factory=list)  # pending에서 찾지 못한 id


def existing_hashes(db: Session, user_id: int, hashes: Iterable[str]) -> set[str]:
    """이 사용자에게 이미 저장된 dedup_hash만 골라 돌려준다."""
    wanted = list(set(hashes))
    found: set[str] = set()
    for start in range(0, len(wanted), _HASH_CHUNK):
        chunk = wanted[start : start + _HASH_CHUNK]
        found.update(
            db.scalars(
                select(Transaction.dedup_hash).where(
                    Transaction.user_id == user_id, Transaction.dedup_hash.in_(chunk)
                )
            )
        )
    return found


def save_candidates(
    db: Session, user_id: int, candidates: Sequence[TransactionCandidate]
) -> SaveResult:
    """후보를 거래로 저장한다. dedup_hash가 이미 있거나 같은 묶음에서 반복되면 건너뛴다.

    Raises:
        InvalidCandidate: 가맹점이나 금액이 비어 있는 후보가 있으면 하나도 저장하지 않는다.
    """
    for candidate in candidates:
        reason = missing_required(candidate)
        if reason:
            raise InvalidCandidate(f"{candidate.merchant or '(가맹점 없음)'}: {reason}")

    hashed = [
        (candidate, candidate.dedup_hash or compute_dedup_hash(candidate))
        for candidate in candidates
    ]
    seen = existing_hashes(db, user_id, (dedup for _, dedup in hashed))
    result = SaveResult()
    for candidate, dedup in hashed:
        if dedup in seen:
            result.skipped_duplicates += 1
            continue
        seen.add(dedup)
        transaction = Transaction(
            user_id=user_id,
            occurred_at=candidate.occurred_at,
            amount=candidate.amount,
            merchant=candidate.merchant.strip()[:_MERCHANT_MAX],
            category=candidate.category[:_CATEGORY_MAX] if candidate.category else None,
            payment_method=(
                candidate.payment_method[:_PAYMENT_METHOD_MAX] if candidate.payment_method else None
            ),
            source=candidate.source,
            memo=candidate.memo,
            dedup_hash=dedup,
        )
        db.add(transaction)
        result.saved.append(transaction)
    db.flush()
    return result


def _pending_from_runs(db: Session, user_id: int) -> dict[str, TransactionCandidate]:
    """사용자의 최근 실행 결과에 담긴 pending 후보를 dedup_hash로 모은다(최신 실행 우선)."""
    summaries = db.scalars(
        select(AgentRun.output_summary)
        .join(Agent, Agent.id == AgentRun.agent_id)
        .where(Agent.user_id == user_id)
        .order_by(AgentRun.id.desc())
        .limit(_PENDING_LOOKBACK_RUNS)
    )
    found: dict[str, TransactionCandidate] = {}
    for summary in summaries:
        if not isinstance(summary, dict):
            continue
        for raw in summary.get(DataKey.PENDING) or []:
            try:
                candidate = TransactionCandidate.model_validate(raw)
            except ValueError:
                continue
            if candidate.dedup_hash:
                found.setdefault(candidate.dedup_hash, candidate)
    return found


def confirm_pending(db: Session, user_id: int, ids: Sequence[str]) -> ConfirmResult:
    """사용자가 확인한 pending 후보를 저장한다.

    pending 후보는 거래 테이블에 없고 실행 결과(AgentRun.output_summary["pending"])에만 있다.
    그래서 id는 후보의 dedup_hash(save_transactions가 pending 후보마다 채워 준다)다.
    찾지 못한 id는 not_found에 담고, 이미 저장된 거래와 겹치면 skipped_duplicates로 센다.
    사용자가 값을 고쳐서 확정하는 경우는 save_candidates를 직접 쓴다.
    """
    pending = _pending_from_runs(db, user_id)
    unique_ids = list(dict.fromkeys(ids))
    candidates = [pending[i] for i in unique_ids if i in pending]
    result = ConfirmResult(not_found=[i for i in unique_ids if i not in pending])
    saved = save_candidates(db, user_id, candidates)
    result.saved = saved.saved
    result.skipped_duplicates = saved.skipped_duplicates
    return result


def learn_category_rule(db: Session, user_id: int, merchant: str, category: str) -> CategoryRule:
    """사용자가 가맹점의 카테고리를 고치면 그 가맹점명을 키워드로 규칙을 만든다(있으면 갱신).

    다음 categorize부터 이 규칙이 LLM과 기본 사전보다 먼저 적용된다.

    Raises:
        ValueError: 가맹점명이나 카테고리가 비어 있음.
    """
    keyword = merchant.strip()[:_KEYWORD_MAX]
    category = category.strip()[:_CATEGORY_MAX]
    if not normalize_text(keyword) or not category:
        raise ValueError("가맹점과 카테고리를 입력해 주세요.")
    rule = db.scalar(
        select(CategoryRule).where(CategoryRule.user_id == user_id, CategoryRule.keyword == keyword)
    )
    if rule is None:
        rule = CategoryRule(user_id=user_id, keyword=keyword, category=category)
        db.add(rule)
    else:
        rule.category = category
    db.flush()
    return rule
