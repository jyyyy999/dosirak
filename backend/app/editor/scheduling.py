"""W1 스케줄러로 가는 얇은 어댑터. 버전이 바뀌면 예약 실행을 다시 등록해야 한다.

W1의 app.engine.reschedule_agent(agent_id)를 부른다. 그 함수는 자기 세션으로 현재 버전을 읽으므로
반드시 버전 저장을 commit한 뒤에 부른다. 엔진을 불러올 수 없으면(import 실패) 조용히 건너뛴다.
"""

import inspect
import logging
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)


def _engine_reschedule() -> Callable[[int], Any] | None:
    try:
        from app.engine import reschedule_agent
    except ImportError:
        return None
    fn: Callable[[int], Any] = reschedule_agent
    return fn


async def reschedule_agent(agent_id: int) -> None:
    """현재 버전 기준으로 예약 실행을 다시 등록한다.

    버전 저장이 끝난 뒤 부르므로 실패해도 예외를 올리지 않고 로그만 남긴다.
    """
    fn = _engine_reschedule()
    if fn is None:
        logger.info("엔진(reschedule_agent)을 불러올 수 없어 건너뜁니다: agent_id=%s", agent_id)
        return
    try:
        result = fn(agent_id)
        if inspect.isawaitable(result):
            await result
    except Exception:
        logger.exception("예약 재등록에 실패했습니다: agent_id=%s", agent_id)
