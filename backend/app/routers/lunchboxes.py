from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from app.catalog import CATALOG
from app.db import utcnow
from app.deps import CurrentUser, DbSession
from app.editor import service
from app.engine.block import SEOUL
from app.lunchboxes import default_box, lock_owner
from app.models import Agent, AgentRun, AgentVersion, Lunchbox
from app.schemas.agents import AgentCreate, AgentDetail
from app.templates import list_template_infos, list_template_keys, load_template

router = APIRouter(tags=["lunchboxes"])
Name = Annotated[str, Field(min_length=1, max_length=100)]
Icon = Annotated[str, Field(min_length=1, max_length=64)]


class BoxCreate(BaseModel):
    name: Name
    icon: Icon = "basket"


class BoxPatch(BaseModel):
    name: Name | None = None
    icon: Icon | None = None


class Order(BaseModel):
    ids: list[int]


class Move(BaseModel):
    lunchbox_id: int


class BoxOut(BoxCreate):
    id: int
    position: int


class AgentSummary(BaseModel):
    id: int
    name: str
    enabled: bool
    ingredient_count: int
    today_count: int


class BoxDetail(BoxOut):
    agents: list[AgentSummary] = Field(default_factory=list)


class Ingredient(BaseModel):
    display_name: str
    icon: str


class Recipe(BaseModel):
    key: str
    name: str
    description: str
    icon: str
    suggested_lunchbox: str
    ingredients: list[Ingredient]


def owned(db: DbSession, user_id: int, box_id: int) -> Lunchbox:
    box = db.scalar(select(Lunchbox).where(Lunchbox.user_id == user_id, Lunchbox.id == box_id))
    if box is None:
        raise HTTPException(404, "도시락을 찾을 수 없습니다.")
    return box


@router.get("/lunchboxes")
def boxes(user: CurrentUser, db: DbSession) -> list[BoxDetail]:
    result = {
        b.id: BoxDetail.model_validate(b, from_attributes=True)
        for b in db.scalars(
            select(Lunchbox)
            .where(Lunchbox.user_id == user.id)
            .order_by(Lunchbox.position, Lunchbox.id)
        )
    }
    start = utcnow().astimezone(SEOUL).replace(hour=0, minute=0, second=0, microsecond=0)
    runs = (
        select(func.count(AgentRun.id))
        .where(
            AgentRun.agent_id == Agent.id,
            AgentRun.started_at >= start,
            AgentRun.started_at < start + timedelta(days=1),
        )
        .scalar_subquery()
    )
    rows = db.execute(
        select(Agent, AgentVersion.config_json, runs)
        .outerjoin(
            AgentVersion,
            (AgentVersion.id == Agent.current_version_id) & (AgentVersion.agent_id == Agent.id),
        )
        .where(Agent.user_id == user.id)
        .order_by(Agent.id)
    )
    for agent, config, count in rows:
        if agent.lunchbox_id in result:
            config = config or {}
            result[agent.lunchbox_id].agents.append(
                AgentSummary(
                    id=agent.id,
                    name=agent.name,
                    enabled=agent.enabled,
                    ingredient_count=sum(len(config.get(k, [])) for k in ("steps", "outputs")),
                    today_count=count,
                )
            )
    return list(result.values())


@router.post("/lunchboxes", response_model=BoxOut, status_code=201)
def create(body: BoxCreate, user: CurrentUser, db: DbSession) -> Lunchbox:
    lock_owner(db, user.id)
    default_box(db, user.id)
    last = db.scalar(select(func.max(Lunchbox.position)).where(Lunchbox.user_id == user.id))
    box = Lunchbox(user_id=user.id, position=last + 1, **body.model_dump())
    db.add(box)
    db.commit()
    return box


@router.patch("/lunchboxes/{box_id}", response_model=BoxOut)
def patch(box_id: int, body: BoxPatch, user: CurrentUser, db: DbSession) -> Lunchbox:
    lock_owner(db, user.id)
    box = owned(db, user.id, box_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is None:
            raise HTTPException(422, "이름과 아이콘을 입력해 주세요.")
        setattr(box, key, value)
    db.commit()
    return box


@router.delete("/lunchboxes/{box_id}", status_code=204)
def delete(box_id: int, user: CurrentUser, db: DbSession) -> None:
    lock_owner(db, user.id)
    box = owned(db, user.id, box_id)
    target = default_box(db, user.id)
    if target.id == box_id:
        raise HTTPException(409, "기본 도시락은 삭제할 수 없습니다.")
    db.execute(
        update(Agent)
        .where(Agent.user_id == user.id, Agent.lunchbox_id == box_id)
        .values(lunchbox_id=target.id)
    )
    db.delete(box)
    db.commit()


@router.post("/lunchboxes/reorder", status_code=204)
def reorder(body: Order, user: CurrentUser, db: DbSession) -> None:
    lock_owner(db, user.id)
    rows = {b.id: b for b in db.scalars(select(Lunchbox).where(Lunchbox.user_id == user.id))}
    if set(body.ids) != rows.keys() or len(rows) != len(body.ids):
        raise HTTPException(422, "내 도시락을 한 번씩 지정해 주세요.")
    for position, box_id in enumerate(body.ids):
        rows[box_id].position = position
    db.commit()


@router.post("/agents/{agent_id}/move", status_code=204)
def move(agent_id: int, body: Move, user: CurrentUser, db: DbSession) -> None:
    lock_owner(db, user.id)
    target = owned(db, user.id, body.lunchbox_id)
    changed = db.execute(
        update(Agent)
        .where(Agent.user_id == user.id, Agent.id == agent_id)
        .values(lunchbox_id=target.id)
    )
    if not changed.rowcount:
        raise HTTPException(404, "반찬을 찾을 수 없습니다.")
    db.commit()


class Cook(Move):
    name: Name | None = None


@router.get("/recipes")
def recipes(user: CurrentUser) -> list[Recipe]:
    result = []
    for info in list_template_infos():
        config = load_template(info.key)
        ingredients = [
            CATALOG[step["block"]] for step in config["steps"] + config.get("outputs", [])
        ]
        result.append(
            Recipe(
                key=info.key,
                name=info.name,
                description=info.description,
                icon=info.icon,
                suggested_lunchbox=info.category_label,
                ingredients=[Ingredient(display_name=i[0], icon=i[2]) for i in ingredients],
            )
        )
    return result


@router.post("/recipes/{key}/cook", response_model=AgentDetail, status_code=201)
async def cook(key: str, body: Cook, user: CurrentUser, db: DbSession) -> AgentDetail:
    if key not in list_template_keys():
        raise HTTPException(404, "레시피를 찾을 수 없습니다.")
    try:
        return await service.create_agent(
            db, user_id=user.id, body=AgentCreate(template_key=key, **body.model_dump())
        )
    except service.EditorError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
