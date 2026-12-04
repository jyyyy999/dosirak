"""save_transactions 블록: 거래 후보를 저장하거나 사용자 확인 대기(pending)로 보낸다.

후보마다 순서대로 판단한다.
1. dedup_hash(없으면 계산)가 이미 저장된 거래와 같거나 이번 묶음에서 반복되면 건너뛴다.
2. 확인이 필요하면 pending: upstream이 pending_reason을 달았거나, 가맹점·금액이 비었거나,
   confidence < min_confidence 이거나, confirm_before_save가 켜져 있을 때.
3. 그 외에는 저장한다.
pending 후보에는 dedup_hash를 채워서, 앱이 POST /transactions/confirm(또는 confirm_pending)으로
확정할 때 id로 쓸 수 있게 한다. 이 블록은 flush까지만 하고 commit은 엔진이 한다.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.blocks.ledger_ai.common import candidate_hashes, coerce_candidates, missing_required
from app.blocks.ledger_ai.service import existing_hashes, save_candidates
from app.engine.block import Block, RunContext, register_block
from app.schemas.data import DataKey, TransactionCandidate

DEFAULT_REVIEW_REASON = "저장 전에 확인해 주세요"


class SaveTransactionsConfig(BaseModel):
    """거래 저장"""

    model_config = ConfigDict(extra="forbid")

    min_confidence: float = Field(
        title="최소 확신도",
        default=0.7,
        ge=0,
        le=1,
        description="자동 저장 최소 신뢰도(0~1). 이보다 낮으면 확인 대기로 보낸다",
    )
    confirm_before_save: bool = Field(
        title="저장 전 확인",
        default=True,
        description="저장 전 확인. 켜면 아무것도 저장하지 않고 모두 확인 대기로 보낸다",
    )


def _review_reason(candidate: TransactionCandidate, config: SaveTransactionsConfig) -> str | None:
    """확인이 필요한 이유(한국어). 필요 없으면 None."""
    if candidate.pending_reason:
        return candidate.pending_reason
    missing = missing_required(candidate)
    if missing:
        return missing
    if candidate.confidence is not None and candidate.confidence < config.min_confidence:
        return f"읽은 내용이 확실하지 않아요(신뢰도 {candidate.confidence:.2f})"
    if config.confirm_before_save:
        return DEFAULT_REVIEW_REASON
    return None


@register_block
class SaveTransactionsBlock(Block[SaveTransactionsConfig]):
    name = "save_transactions"
    description = (
        "거래 후보('transactions')를 거래 내역으로 저장한다. 이미 저장된 거래(같은 일시·가맹점·"
        "금액)는 건너뛰고, 저장된 거래 id를 'saved_transaction_ids'에 담는다. 신뢰도가 낮거나 "
        "값이 비었거나 '저장 전 확인'이 켜져 있으면 저장하지 않고 'pending'(확인 대기)으로 보낸다. "
        "가계부 에이전트의 마지막 단계에 쓴다."
    )
    config_schema = SaveTransactionsConfig
    input_keys = (DataKey.TRANSACTIONS,)
    output_keys = (DataKey.SAVED_TRANSACTION_IDS, DataKey.PENDING)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: SaveTransactionsConfig
    ) -> dict[str, Any]:
        candidates = coerce_candidates(data.get(DataKey.TRANSACTIONS))
        previous_pending = coerce_candidates(data.get(DataKey.PENDING))
        previous_saved: list[int] = list(data.get(DataKey.SAVED_TRANSACTION_IDS) or [])

        hashed = [(c, candidate_hashes(c)) for c in candidates]
        stored = existing_hashes(ctx.db, ctx.user_id, (h for _, hashes in hashed for h in hashes))
        seen = stored | {h for c in previous_pending for h in candidate_hashes(c)}

        to_save: list[TransactionCandidate] = []
        pending: list[TransactionCandidate] = []
        for candidate, hashes in hashed:
            if not seen.isdisjoint(hashes):
                continue
            seen.update(hashes)
            candidate = candidate.model_copy(update={"dedup_hash": hashes[0]})
            reason = _review_reason(candidate, config)
            if reason:
                pending.append(candidate.model_copy(update={"pending_reason": reason}))
            else:
                to_save.append(candidate)

        result = save_candidates(ctx.db, ctx.user_id, to_save)
        return {
            DataKey.SAVED_TRANSACTION_IDS: [*previous_saved, *(t.id for t in result.saved)],
            DataKey.PENDING: [*previous_pending, *pending],
        }
