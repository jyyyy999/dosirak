"""W1 스케줄러로 가는 얇은 어댑터. 버전이 바뀌면 예약 실행을 다시 등록해야 한다.

W1의 reschedule_agent가 아직 없으면(import 실패) 조용히 건너뛴다.
"""

import inspect
import logging
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)


def _engine_reschedule() -> Callable[[int], Any] | None:
    # TODO(w1): app.engine.scheduler.reschedule_agent(agent_id: int)를 가정했다.
    #   동기 함수와 async 함수 모두 허용한다.
    #   이름·위치가 다르면 이 import만 고치면 된다.
    try:
        from app.engine.scheduler import reschedule_agent  # type: ignore[import-not-found]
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
        logger.info("reschedule_agent(W1)가 아직 없어 건너뜁니다: agent_id=%s", agent_id)
        return
    try:
        result = fn(agent_id)
        if inspect.isawaitable(result):
            await result
    except Exception:
        logger.exception("예약 재등록에 실패했습니다: agent_id=%s", agent_id)
