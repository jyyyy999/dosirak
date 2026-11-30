from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.blocks.ledger_ai.common import compute_dedup_hash
from app.blocks.ledger_ai.service import (
    InvalidCandidate,
    confirm_pending,
    learn_category_rule,
    save_candidates,
)
from app.models import (
    Agent,
    AgentRun,
    AgentVersion,
    CategoryRule,
    Transaction,
    TransactionSource,
    User,
)
from app.schemas.data import TransactionCandidate
from tests.ledger_ai.conftest import NOW


def candidate(merchant: str = "스타벅스", amount: int = 4500, **extra: Any) -> TransactionCandidate:
    item = TransactionCandidate(
        occurred_at=NOW, amount=amount, merchant=merchant, source=TransactionSource.RECEIPT, **extra
    )
    return item.model_copy(update={"dedup_hash": compute_dedup_hash(item)})


def add_run(db: Session, user: User, pending: list[TransactionCandidate]) -> AgentRun:
    agent = Agent(user_id=user.id, name="가계부")
    db.add(agent)
    db.flush()
    version = AgentVersion(agent_id=agent.id, version=1, config_json={})
    db.add(version)
    db.flush()
    run = AgentRun(
        agent_id=agent.id,
        version_id=version.id,
        trigger="manual_input",
        output_summary={"pending": [p.model_dump(mode="json") for p in pending]},
    )
    db.add(run)
    db.flush()
    return run


def stored(db: Session) -> list[Transaction]:
    return list(db.scalars(select(Transaction).order_by(Transaction.id)))


# --- save_candidates ---------------------------------------------------------


def test_save_candidates_saves_and_skips_duplicates(db: Session, user: User) -> None:
    first = save_candidates(db, user.id, [candidate(), candidate("CU", 1200)])
    assert [t.merchant for t in first.saved] == ["스타벅스", "CU"] and first.skipped_duplicates == 0
    again = save_candidates(db, user.id, [candidate(), candidate("GS25", 900)])
    assert [t.merchant for t in again.saved] == ["GS25"] and again.skipped_duplicates == 1
    assert len(stored(db)) == 3


def test_save_candidates_computes_missing_hash(db: Session, user: User) -> None:
    raw = TransactionCandidate(
        occurred_at=NOW, amount=100, merchant="X", source=TransactionSource.MANUAL
    )
    (row,) = save_candidates(db, user.id, [raw]).saved
    assert row.dedup_hash == compute_dedup_hash(raw)


def test_save_candidates_rejects_invalid_and_saves_nothing(db: Session, user: User) -> None:
    with pytest.raises(InvalidCandidate, match="가맹점"):
        save_candidates(db, user.id, [candidate("정상"), candidate("", 100)])
    with pytest.raises(InvalidCandidate, match="금액"):
        save_candidates(db, user.id, [candidate("정상", 0)])
    assert stored(db) == []


def test_save_candidates_keeps_negative_amount_for_cancellation(db: Session, user: User) -> None:
    (row,) = save_candidates(db, user.id, [candidate(amount=-4500)]).saved
    assert row.amount == -4500


def test_save_candidates_dedup_is_per_user(db: Session, user: User, other_user: User) -> None:
    save_candidates(db, user.id, [candidate()])
    assert len(save_candidates(db, other_user.id, [candidate()]).saved) == 1


def test_save_candidates_handles_more_hashes_than_one_query_chunk(db: Session, user: User) -> None:
    items = [candidate(f"가게{i}", 100 + i) for i in range(1200)]
    assert len(save_candidates(db, user.id, items).saved) == 1200
    assert save_candidates(db, user.id, items).skipped_duplicates == 1200


# --- confirm_pending ---------------------------------------------------------


def test_confirm_pending_saves_by_dedup_hash(db: Session, user: User) -> None:
    a, b = candidate("스타벅스"), candidate("CU", 1200)
    add_run(db, user, [a, b])
    result = confirm_pending(db, user.id, [b.dedup_hash])
    assert [t.merchant for t in result.saved] == ["CU"]
    assert result.not_found == [] and result.skipped_duplicates == 0
    assert [t.merchant for t in stored(db)] == ["CU"]


def test_confirm_pending_reports_unknown_ids_and_duplicates(db: Session, user: User) -> None:
    a = candidate()
    add_run(db, user, [a])
    confirm_pending(db, user.id, [a.dedup_hash])
    again = confirm_pending(db, user.id, [a.dedup_hash, a.dedup_hash, "nope"])
    assert again.saved == [] and again.skipped_duplicates == 1
    assert again.not_found == ["nope"]
    assert len(stored(db)) == 1


def test_confirm_pending_cannot_see_other_users_pending(
    db: Session, user: User, other_user: User
) -> None:
    secret = candidate("남의것")
    add_run(db, other_user, [secret])
    result = confirm_pending(db, user.id, [secret.dedup_hash])
    assert result.saved == [] and result.not_found == [secret.dedup_hash]
    assert stored(db) == []


def test_confirm_pending_uses_newest_run_for_same_hash(db: Session, user: User) -> None:
    old = candidate(memo="옛날")
    new = old.model_copy(update={"memo": "최신"})
    add_run(db, user, [old])
    add_run(db, user, [new])
    (row,) = confirm_pending(db, user.id, [old.dedup_hash]).saved
    assert row.memo == "최신"


def test_confirm_pending_ignores_runs_without_pending_and_bad_items(
    db: Session, user: User
) -> None:
    good = candidate()
    run = add_run(db, user, [good])
    run.output_summary = {"pending": [{"garbage": 1}, good.model_dump(mode="json")], "push": []}
    add_run(db, user, [])
    db.flush()
    assert len(confirm_pending(db, user.id, [good.dedup_hash]).saved) == 1


def test_confirm_pending_refuses_candidate_that_still_lacks_required_values(
    db: Session, user: User
) -> None:
    incomplete = candidate("", 0)
    add_run(db, user, [incomplete])
    with pytest.raises(InvalidCandidate):
        confirm_pending(db, user.id, [incomplete.dedup_hash])
    assert stored(db) == []


def test_confirm_pending_with_no_ids(db: Session, user: User) -> None:
    result = confirm_pending(db, user.id, [])
    assert result.saved == [] and result.not_found == []


# --- learn_category_rule -----------------------------------------------------


def rules(db: Session) -> list[CategoryRule]:
    return list(db.scalars(select(CategoryRule).order_by(CategoryRule.id)))


def test_learn_creates_rule(db: Session, user: User) -> None:
    rule = learn_category_rule(db, user.id, " 동네빵집 ", " 식비 ")
    assert (rule.user_id, rule.keyword, rule.category) == (user.id, "동네빵집", "식비")
    assert len(rules(db)) == 1


def test_learn_updates_existing_rule_instead_of_duplicating(db: Session, user: User) -> None:
    learn_category_rule(db, user.id, "동네빵집", "식비")
    learn_category_rule(db, user.id, "동네빵집", "카페")
    (rule,) = rules(db)
    assert rule.category == "카페"


def test_learn_is_per_user(db: Session, user: User, other_user: User) -> None:
    learn_category_rule(db, user.id, "동네빵집", "식비")
    learn_category_rule(db, other_user.id, "동네빵집", "쇼핑")
    assert {(r.user_id, r.category) for r in rules(db)} == {
        (user.id, "식비"),
        (other_user.id, "쇼핑"),
    }


@pytest.mark.parametrize(("merchant", "category"), [("", "식비"), ("   ", "식비"), ("가게", " ")])
def test_learn_rejects_blank_values(db: Session, user: User, merchant: str, category: str) -> None:
    with pytest.raises(ValueError):
        learn_category_rule(db, user.id, merchant, category)
    assert rules(db) == []


async def test_learned_rule_is_applied_by_categorize(
    db: Session, user: User, make_ctx: Any
) -> None:
    from app.engine.block import get_block
    from app.schemas.data import DataKey

    learn_category_rule(db, user.id, "동네빵집", "식비")
    block = get_block("categorize")
    out = await block.run(
        make_ctx(), {DataKey.TRANSACTIONS: [candidate("동네빵집 본점")]}, block.parse_config({})
    )
    assert out[DataKey.TRANSACTIONS][0].category == "식비"
