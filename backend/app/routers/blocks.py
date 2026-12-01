"""등록된 블록의 편집·표시용 메타데이터."""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.deps import CurrentUser
from app.editor.summary import block_label
from app.engine.block import BLOCK_REGISTRY


class BlockMetadata(BaseModel):
    name: str
    label: str
    description: str
    config_schema: dict[str, Any]


router = APIRouter(tags=["blocks"])


@router.get("/blocks")
def list_blocks(user: CurrentUser) -> list[BlockMetadata]:
    return [
        BlockMetadata(
            name=name,
            label=block_label(name, BLOCK_REGISTRY),
            description=block.description,
            config_schema=block.config_schema.model_json_schema(),
        )
        for name, block in sorted(BLOCK_REGISTRY.items())
    ]
