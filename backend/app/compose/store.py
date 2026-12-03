"""새 반찬 제안 보관소(프로세스 메모리, 30분 만료). 편집기 수정안 보관소와 같은 전제다."""

import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from app.db import utcnow

COMPOSE_TTL = timedelta(minutes=30)


@dataclass(frozen=True)
class StoredCompose:
    id: str
    user_id: int
    message: str
    config: dict[str, Any]
    lunchbox_id: int | None
    new_lunchbox_name: str | None
    created_at: datetime
    expires_at: datetime
    agent_id: int | None = None  # 확정되면 만든 반찬 id
    claimed: bool = field(default=False)


class ComposeNotFound(LookupError):
    pass


class ComposeExpired(LookupError):
    pass


class ComposeAlreadyConfirmed(LookupError):
    pass


class ComposeStore:
    def __init__(
        self, ttl: timedelta = COMPOSE_TTL, clock: Callable[[], datetime] = utcnow
    ) -> None:
        self.ttl = ttl
        self.clock = clock
        self._items: dict[str, StoredCompose] = {}
        self._lock = threading.Lock()

    def add(
        self,
        *,
        user_id: int,
        message: str,
        config: dict[str, Any],
        lunchbox_id: int | None,
        new_lunchbox_name: str | None,
    ) -> StoredCompose:
        now = self.clock()
        item = StoredCompose(
            id=secrets.token_urlsafe(16),
            user_id=user_id,
            message=message,
            config=config,
            lunchbox_id=lunchbox_id,
            new_lunchbox_name=new_lunchbox_name,
            created_at=now,
            expires_at=now + self.ttl,
        )
        with self._lock:
            for key in [k for k, p in self._items.items() if now >= p.expires_at + self.ttl]:
                del self._items[key]
            self._items[item.id] = item
        return item

    def get(self, proposal_id: str, *, user_id: int) -> StoredCompose:
        """Raises: ComposeNotFound, ComposeExpired, ComposeAlreadyConfirmed."""
        with self._lock:
            item = self._items.get(proposal_id)
        if item is None or item.user_id != user_id:
            raise ComposeNotFound(proposal_id)
        if item.claimed:
            raise ComposeAlreadyConfirmed(proposal_id)
        if self.clock() >= item.expires_at:
            raise ComposeExpired(proposal_id)
        return item

    def claim(self, proposal_id: str, *, user_id: int) -> StoredCompose:
        """확정을 시작한다. 같은 제안을 두 번 확정하지 못하게 한다(동시 요청 포함)."""
        with self._lock:
            item = self._items.get(proposal_id)
            if item is None or item.user_id != user_id:
                raise ComposeNotFound(proposal_id)
            if item.claimed:
                raise ComposeAlreadyConfirmed(proposal_id)
            if self.clock() >= item.expires_at:
                raise ComposeExpired(proposal_id)
            claimed = replace(item, claimed=True)
            self._items[proposal_id] = claimed
            return claimed

    def finish(self, proposal_id: str, agent_id: int) -> None:
        with self._lock:
            item = self._items.get(proposal_id)
            if item is not None:
                self._items[proposal_id] = replace(item, agent_id=agent_id)

    def release(self, proposal_id: str) -> None:
        """확정이 실패하면 다시 확정할 수 있게 되돌린다."""
        with self._lock:
            item = self._items.get(proposal_id)
            if item is not None:
                self._items[proposal_id] = replace(item, claimed=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


compose_store = ComposeStore()


def get_compose_store() -> ComposeStore:
    """FastAPI 의존성. 테스트에서 교체한다."""
    return compose_store
