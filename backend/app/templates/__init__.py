"""에이전트 템플릿. 파일 이름(확장자 제외)이 template_key다.

템플릿은 AgentConfig JSON이다. 새 에이전트는 템플릿을 복사해 버전 1로 저장한다.

JSON 최상위의 `meta`는 앱의 "템플릿으로 추가" 목록에 쓸 부가 정보(설명·아이콘 키·카테고리)다.
AgentConfig는 모르는 키를 거부하므로 로드할 때 `meta`를 떼어 따로 보관한다.
`load_template()`은 meta가 없는 AgentConfig dict만 돌려준다(이름은 AgentConfig.name).
"""

import json
from functools import cache
from importlib import resources
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# 앱이 목록을 묶을 때 쓰는 카테고리 키와 한국어 이름.
CATEGORY_LABELS: dict[str, str] = {
    "finance": "돈",
    "health": "건강",
    "study": "학교",
    "life": "일상",
}
TemplateCategory = Literal["finance", "health", "study", "life"]


class TemplateMeta(BaseModel):
    """템플릿 목록 카드에 쓰는 정보. 이름은 AgentConfig.name을 쓴다."""

    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1, max_length=60, description="한 줄 설명(한국어)")
    icon: str = Field(
        pattern=r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$",
        description="아이콘 키(kebab-case, 예: dumbbell). 앱이 키를 아이콘으로 바꾼다",
    )
    category: TemplateCategory = Field(description="카테고리 키. 한국어 이름은 CATEGORY_LABELS")


class TemplateInfo(TemplateMeta):
    """목록용 요약: key + 이름 + meta."""

    key: str
    name: str
    category_label: str


@cache
def _load_all() -> dict[str, tuple[dict[str, Any], TemplateMeta]]:
    templates: dict[str, tuple[dict[str, Any], TemplateMeta]] = {}
    for entry in resources.files(__name__).iterdir():
        if not entry.name.endswith(".json"):
            continue
        key = entry.name.removesuffix(".json")
        raw: dict[str, Any] = json.loads(entry.read_text("utf-8"))
        meta = TemplateMeta.model_validate(raw.pop("meta", None) or {})
        templates[key] = (raw, meta)
    return templates


def list_template_keys() -> list[str]:
    return sorted(_load_all())


def load_template(key: str) -> dict[str, Any]:
    """템플릿 AgentConfig dict 사본을 돌려준다. 없으면 KeyError."""
    templates = _load_all()
    if key not in templates:
        raise KeyError(f"없는 템플릿입니다: {key!r}")
    return json.loads(json.dumps(templates[key][0]))


def load_template_meta(key: str) -> TemplateMeta:
    """템플릿의 목록용 부가 정보. 없으면 KeyError."""
    templates = _load_all()
    if key not in templates:
        raise KeyError(f"없는 템플릿입니다: {key!r}")
    return templates[key][1].model_copy()


def list_template_infos() -> list[TemplateInfo]:
    """모든 템플릿의 key·이름·설명·아이콘·카테고리(키 순서)."""
    return [
        TemplateInfo(
            key=key,
            name=str(config["name"]),
            category_label=CATEGORY_LABELS[meta.category],
            **meta.model_dump(),
        )
        for key, (config, meta) in sorted(_load_all().items())
    ]
