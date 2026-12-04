"""등록된 블록의 편집·표시용 메타데이터."""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.catalog import CATALOG, SENTENCES, field_refs
from app.deps import CurrentUser
from app.engine.block import BLOCK_REGISTRY


class BlockMetadata(BaseModel):
    name: str
    display_name: str
    icon: str
    category: str
    field_refs: list[str]
    text_templates: list[str]
    input_keys: list[str]
    output_keys: list[str]
    label: str
    description: str
    config_schema: dict[str, Any]
    sentence: list[dict[str, Any]] = Field(
        default_factory=list,
        description="문장 틀. {text} 또는 {slot: config 경로, kind} 순서열(app.catalog.SENTENCES)",
    )


router = APIRouter(tags=["blocks"])


def block_metadata(name: str) -> BlockMetadata:
    block = BLOCK_REGISTRY[name]
    return BlockMetadata(
        name=name,
        label=CATALOG[name][0],
        display_name=CATALOG[name][0],
        description=CATALOG[name][1],
        icon=CATALOG[name][2],
        category=CATALOG[name][3],
        input_keys=list(block.input_keys),
        output_keys=list(block.output_keys),
        field_refs=field_refs(name),
        text_templates=[k for k in block.config_schema.model_fields if k.endswith("_template")],
        config_schema=block.config_schema.model_json_schema(),
        sentence=SENTENCES.get(name, []),
    )


@router.get("/blocks")
def list_blocks(user: CurrentUser) -> list[BlockMetadata]:
    return [block_metadata(name) for name in sorted(BLOCK_REGISTRY)]
