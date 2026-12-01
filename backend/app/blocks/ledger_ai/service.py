"""ledger_ai 서비스 함수. 블록과 거래 라우터가 함께 쓴다.

- save_candidates: 거래 후보를 저장한다(dedup_hash 중복은 건너뜀). save_transactions 블록과
  POST /transactions/confirm이 같은 로직을 쓰도록 여기에 둔다.
- confirm_pending: 실행 결과의 pending 후보를 dedup_hash로 찾아 저장한다.
- learn_category_rule: 사용자가 고친 카테고리를 CategoryRule로 배운다.

모든 조회·수정은 user_id로 범위를 제한한다. 함수는 flush까지만 하고 commit은 호출한 쪽이 한다.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.blocks.ledger_ai.common import candidate_hashes, missing_required, normalize_text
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

    hashed = [(candidate, candidate_hashes(candidate)) for candidate in candidates]
    seen = existing_hashes(db, user_id, (h for _, hashes in hashed for h in hashes))
    result = SaveResult()
    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    for candidate, hashes in hashed:
        if not seen.isdisjoint(hashes):
            result.skipped_duplicates += 1
            continue
        seen.update(hashes)
        statement = insert(Transaction).values(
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
            dedup_hash=hashes[0],
        )
        transaction = db.scalar(
            statement.on_conflict_do_nothing(
                index_elements=[Transaction.user_id, Transaction.dedup_hash]
            ).returning(Transaction)
        )
        if transaction is None:
            result.skipped_duplicates += 1
        else:
            result.saved.append(transaction)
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


def confirm_pending(
    db: Session,
    user_id: int,
    ids: Sequence[str],
    *,
    overrides: Mapping[str, TransactionCandidate] | None = None,
) -> ConfirmResult:
    """사용자가 확인한 pending 후보를 저장한다.

    pending 후보는 거래 테이블에 없고 실행 결과(AgentRun.output_summary["pending"])에만 있다.
    그래서 id는 후보의 dedup_hash(save_transactions가 pending 후보마다 채워 준다)다.
    찾지 못한 id는 not_found에 담고, 이미 저장된 거래와 겹치면 skipped_duplicates로 센다.
    사용자 수정값은 원본 후보의 출처와 해시를 유지한 채 저장한다.
    """
    pending = _pending_from_runs(db, user_id)
    unique_ids = list(dict.fromkeys(ids))
    candidates = []
    for candidate_id in unique_ids:
        original = pending.get(candidate_id)
        if original is None:
            continue
        edited = overrides.get(candidate_id) if overrides is not None else None
        candidate = (
            edited.model_copy(update={"dedup_hash": candidate_id, "source": original.source})
            if edited is not None
            else original
        )
        candidates.append(candidate)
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
