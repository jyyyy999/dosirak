from fastapi import APIRouter, HTTPException, status

from app.deps import CurrentUser
from app.engine.block import AgentConfig
from app.schemas.agents import TemplateOut
from app.templates import list_template_keys, load_template

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("", response_model=list[TemplateOut])
def list_templates(user: CurrentUser) -> list[TemplateOut]:
    return [
        TemplateOut(key=key, config=AgentConfig.model_validate(load_template(key)))
        for key in list_template_keys()
    ]


@router.get("/{key}", response_model=TemplateOut)
def get_template(key: str, user: CurrentUser) -> TemplateOut:
    try:
        raw = load_template(key)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "없는 템플릿입니다.") from None
    return TemplateOut(key=key, config=AgentConfig.model_validate(raw))
