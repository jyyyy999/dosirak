"""쉬운 반찬 설정 화면용 API: 문장 빈칸, 앞으로 일어날 일 미리보기, 시험 발송."""

from datetime import UTC, date, datetime
from threading import Lock
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from app.deps import CurrentUser, DbSession
from app.editor import direct
from app.editor.service import shared_specs
from app.engine import push, quiet
from app.engine.block import SEOUL, AgentConfig
from app.friendly.normalize import FriendlyConfigError, expand_friendly
from app.friendly.preview import event_text, upcoming
from app.friendly.sentence import Sentence, build_sentence
from app.models import Agent, AgentVersion
from app.records.spec import CollectionSpec
from app.schemas.data import PushItem

router = APIRouter(prefix="/agents", tags=["friendly"])
_NOT_FOUND = "반찬을 찾을 수 없어요."


def owned_agent(db: DbSession, user_id: int, agent_id: int) -> tuple[Agent, dict[str, Any]]:
    """사용자의 반찬과 현재 설정. 남의 반찬이거나 없으면 404."""
    row = db.execute(
        select(Agent, AgentVersion.config_json)
        .join(
            AgentVersion,
            (AgentVersion.agent_id == Agent.id) & (AgentVersion.id == Agent.current_version_id),
        )
        .where(Agent.id == agent_id, Agent.user_id == user_id)
    ).one_or_none()
    if row is None:
        raise HTTPException(404, _NOT_FOUND)
    return row[0], row[1]


def fridge(db: DbSession, agent: Agent, config: AgentConfig) -> dict[str, CollectionSpec]:
    """이 반찬이 쓸 수 있는 냉장고: 다른 반찬의 냉장고 + 이 설정의 냉장고."""
    return {
        **shared_specs(db, user_id=agent.user_id, exclude_agent_id=agent.id),
        **{c.key: c for c in config.collections},
    }


@router.get("/{agent_id}/sentence", response_model=Sentence, response_model_exclude_none=True)
def get_sentence(agent_id: int, user: CurrentUser, db: DbSession) -> Sentence:
    agent, raw = owned_agent(db, user.id, agent_id)
    try:
        config = AgentConfig.model_validate(raw)
    except ValidationError:
        raise HTTPException(
            422, "저장된 설정을 읽을 수 없어요. 재료로 자세히 보기에서 고쳐 주세요."
        ) from None
    return build_sentence(config, fridge(db, agent, config))


# ---------------------------------------------------------------------------
# 미리보기·시험 발송
# ---------------------------------------------------------------------------

TEST_FIRE_DAILY_LIMIT = 20
PREVIEW_PREFIX = "[미리보기] "


class DraftConfig(BaseModel):
    config: dict[str, Any] = Field(description="저장 전 반찬 설정 초안. 문장 빈칸의 요일·시각 포함")


class UpcomingEvent(BaseModel):
    text: str


class UpcomingOut(BaseModel):
    assumed_record: bool = Field(description="관련 기록이 없어 예시 기록 1개를 가정했는지")
    events: list[UpcomingEvent]


class TestFireOut(BaseModel):
    """바로 보냈으면 deferred_until이 null."""

    deferred_until: datetime | None = Field(
        default=None, description="조용한 시간이라 미뤘으면 보낼 시각(UTC)"
    )


class _DailyCounter:
    """사용자별 하루(서울 기준) 시험 발송 횟수. 서버 프로세스 메모리에 둔다."""

    def __init__(self) -> None:
        self._counts: dict[tuple[int, date], int] = {}
        self._lock = Lock()

    def take(self, user_id: int, day: date, limit: int) -> bool:
        with self._lock:
            for key in [k for k in self._counts if k[1] != day]:
                del self._counts[key]
            used = self._counts.get((user_id, day), 0)
            if used >= limit:
                return False
            self._counts[(user_id, day)] = used + 1
            return True

    def clear(self) -> None:
        with self._lock:
            self._counts.clear()


test_fires = _DailyCounter()


def now_utc() -> datetime:
    return datetime.now(UTC)


def _draft(db: DbSession, agent: Agent, raw: dict[str, Any]) -> AgentConfig:
    """초안 설정을 문장 빈칸까지 합쳐 검증한다. 실패하면 422와 한국어 이유."""
    try:
        expanded = expand_friendly(raw)
    except FriendlyConfigError as exc:
        raise HTTPException(422, exc.message) from None
    version = db.scalar(select(AgentVersion).where(AgentVersion.id == agent.current_version_id))
    assert version is not None
    preview = direct.inspect_config(db, agent, version, expanded)
    if not preview.ok:
        raise HTTPException(422, " ".join(dict.fromkeys(e.message for e in preview.errors)))
    return AgentConfig.model_validate(expanded)


@router.post("/{agent_id}/preview", response_model=UpcomingOut)
def preview_upcoming(
    agent_id: int, body: DraftConfig, user: CurrentUser, db: DbSession
) -> UpcomingOut:
    """초안 설정으로 앞으로 7일 동안 일어날 일(최대 10개). 저장하거나 보내지 않는다."""
    agent, _ = owned_agent(db, user.id, agent_id)
    config = _draft(db, agent, body.config)
    now = now_utc()
    result = upcoming(db, agent, config, fridge(db, agent, config), now)
    db.rollback()  # 계산 중 읽기 외에는 아무것도 남기지 않는다.
    return UpcomingOut(
        assumed_record=result.assumed_record,
        events=[UpcomingEvent(text=event_text(e, now)) for e in result.events],
    )


@router.post(
    "/{agent_id}/test-fire",
    response_model=TestFireOut,
    responses={429: {"description": "하루 시험 발송 횟수 초과"}},
)
async def test_fire(
    agent_id: int, body: DraftConfig, user: CurrentUser, db: DbSession
) -> TestFireOut:
    """초안 설정에서 가장 먼저 일어날 알림 하나를 '[미리보기]'를 붙여 지금 푸시로 보낸다."""
    agent, _ = owned_agent(db, user.id, agent_id)
    config = _draft(db, agent, body.config)
    now = now_utc()
    events = upcoming(db, agent, config, fridge(db, agent, config), now).events
    db.rollback()
    if not events:
        raise HTTPException(422, "앞으로 7일 동안 보낼 알림이 없어요.")
    if not user.expo_push_token:
        raise HTTPException(409, "알림을 받을 기기가 아직 등록되지 않았어요. 알림을 허용해 주세요.")
    if not test_fires.take(user.id, now.astimezone(SEOUL).date(), TEST_FIRE_DAILY_LIMIT):
        raise HTTPException(
            429,
            f"시험 발송은 하루 {TEST_FIRE_DAILY_LIMIT}번까지 할 수 있어요. 내일 다시 해 주세요.",
        )
    first = events[0]
    item = PushItem(title=PREVIEW_PREFIX + first.title, body=first.body, deeplink=first.deeplink)
    window = quiet.quiet_window(db, user.id)
    release = window.release_at(now) if window else None
    await quiet.deliver(db, user.id, user.expo_push_token, [item], now, push.send_push)
    return TestFireOut(deferred_until=release)
