"""설정 수정안 보관소(프로세스 메모리, 30분 만료).

DB 모델에 수정안 테이블이 없어서(공용 인터페이스라 W2가 추가하지 않음) 메모리에 둔다.
- 서버를 재시작하면 사라진다(사용자는 다시 요청하면 된다).
- uvicorn 워커가 여러 개면 워커끼리 공유되지 않는다. 배포는 단일 프로세스를 전제로 한다.
DB 테이블로 옮기자는 제안은 PR "인터페이스 변경 요청"에 적었다.
"""

import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.db import utcnow

PROPOSAL_TTL = timedelta(minutes=30)


@dataclass(frozen=True)
class StoredProposal:
    id: str
    user_id: int
    agent_id: int
    base_version_id: int
    patch: list[dict[str, Any]]
    new_config: dict[str, Any]
    diff_summary: list[str]
    message: str
    created_at: datetime
    expires_at: datetime


class ProposalNotFoundError(LookupError):
    pass


class ProposalExpiredError(LookupError):
    pass


class ProposalStore:
    def __init__(
        self, ttl: timedelta = PROPOSAL_TTL, clock: Callable[[], datetime] = utcnow
    ) -> None:
        self.ttl = ttl
        self.clock = clock
        self._items: dict[str, StoredProposal] = {}
        self._lock = threading.Lock()

    def add(
        self,
        *,
        user_id: int,
        agent_id: int,
        base_version_id: int,
        patch: list[dict[str, Any]],
        new_config: dict[str, Any],
        diff_summary: list[str],
        message: str,
    ) -> StoredProposal:
        now = self.clock()
        proposal = StoredProposal(
            id=secrets.token_urlsafe(16),
            user_id=user_id,
            agent_id=agent_id,
            base_version_id=base_version_id,
            patch=patch,
            new_config=new_config,
            diff_summary=diff_summary,
            message=message,
            created_at=now,
            expires_at=now + self.ttl,
        )
        with self._lock:
            self._purge(now)
            self._items[proposal.id] = proposal
        return proposal

    def get(self, proposal_id: str, *, user_id: int, agent_id: int) -> StoredProposal:
        """사용자·에이전트가 맞는 수정안.

        Raises:
            ProposalNotFoundError: 없거나 다른 사용자·에이전트의 수정안.
            ProposalExpiredError: 만료됨.
        """
        with self._lock:
            proposal = self._items.get(proposal_id)
        if proposal is None or proposal.user_id != user_id or proposal.agent_id != agent_id:
            raise ProposalNotFoundError(proposal_id)
        if self.clock() >= proposal.expires_at:
            self.discard(proposal_id)
            raise ProposalExpiredError(proposal_id)
        return proposal

    def discard(self, proposal_id: str) -> None:
        with self._lock:
            self._items.pop(proposal_id, None)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)

    def _purge(self, now: datetime) -> None:
        # 만료 후 ttl만큼 더 지난 것만 지운다. 그 전까지는 "만료됨"(410)으로 알려줄 수 있다.
        for key in [k for k, p in self._items.items() if now >= p.expires_at + self.ttl]:
            del self._items[key]


proposal_store = ProposalStore()


def get_proposal_store() -> ProposalStore:
    """FastAPI 의존성. 테스트에서 교체한다."""
    return proposal_store
