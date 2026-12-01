"""커밋이 끝난 뒤에 data_changed 트리거를 발생시키는 도우미.

블록은 flush까지만 하고 commit은 엔진이 한다. 그런데 data_changed로 깨어나는 다른 에이전트
(예: 수업 알림)는 자기 세션으로 DB를 읽으므로, 커밋 전에 실행하면 방금 저장한 과제를 못 본다.
그래서 블록은 `emit_after_commit`으로 예약만 하고, 세션의 commit이 성공한 뒤에 실행한다.
rollback되면 예약은 버려진다(저장되지 않은 변경으로 알림 계획을 바꾸지 않는다).

TODO(w1): 엔진 러너가 "커밋 뒤 훅"을 직접 제공하면 이 모듈을 지우고 그것을 쓴다.
"""

import asyncio
import logging

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.engine.block import DataEntity

logger = logging.getLogger(__name__)

_INFO_KEY = "dosirak.emit_after_commit"
_BACKGROUND: set["asyncio.Task[None]"] = set()  # 실행 중 작업이 GC로 사라지지 않게 잡아 둔다.


def emit_after_commit(db: Session, user_id: int, entity: DataEntity) -> None:
    """db의 다음 commit이 성공하면 emit_data_changed(user_id, entity)를 실행하도록 예약한다."""
    db.info.setdefault(_INFO_KEY, set()).add((user_id, entity))


async def _emit(user_id: int, entity: DataEntity) -> None:
    from app.engine import emit_data_changed  # 엔진이 블록을 import하므로 늦게 가져온다.

    try:
        await emit_data_changed(user_id, entity)
    except Exception:
        # 이미 저장된 변경은 되돌리지 않는다. 알림 계획은 다음 예약 실행에서 맞춰진다.
        logger.exception("data_changed(%s) 트리거 실행에 실패했습니다.", entity)


@event.listens_for(Session, "after_commit")
def _fire_after_commit(session: Session) -> None:
    pending: set[tuple[int, DataEntity]] | None = session.info.pop(_INFO_KEY, None)
    if not pending:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning("실행 중인 이벤트 루프가 없어 data_changed 트리거를 건너뜁니다.")
        return
    for user_id, entity in sorted(pending):
        task = loop.create_task(_emit(user_id, entity))
        _BACKGROUND.add(task)
        task.add_done_callback(_BACKGROUND.discard)


@event.listens_for(Session, "after_rollback")
def _drop_on_rollback(session: Session) -> None:
    session.info.pop(_INFO_KEY, None)
