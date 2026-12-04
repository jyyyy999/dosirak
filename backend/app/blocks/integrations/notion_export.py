"""notion_export 블록: 요약('summary')을 노션 페이지로 만든다(선택 기능, 기본 꺼짐).

경로 템플릿 "수업정리/{과목}/{날짜}"의 {이름}은 이번 실행에서 저장한 기록의 필드 라벨(key) 값이다.
노션 실패는 실행 전체를 실패시키지 않는다(이미 저장한 요약과 받아쓰기 비용을 지키려고).
대신 'notion_pages'에 실패를 남기고 푸시로 알린다.
"""

import logging
import re
from typing import Any

from pydantic import Field, field_validator

from app.engine.block import Block, EmptyConfig, RunContext, register_block
from app.schemas.data import DataKey, PushItem, RecordCandidate

from ..media.keys import NOTION_PAGES
from . import notion

logger = logging.getLogger(__name__)

MISSING_VALUE = "미정"
_VARIABLE = re.compile(r"\{([^{}]+)\}")


class NotionExportConfig(EmptyConfig):
    enabled: bool = Field(
        title="노션 내보내기", default=False, description="노션 내보내기 사용 여부(기본 꺼짐)"
    )
    parent_page_id: str = Field(
        title="노션 부모 페이지",
        default="",
        max_length=300,
        description="요약 페이지를 넣을 노션 부모 페이지 id 또는 URL(통합에 공유돼 있어야 함)",
    )
    path_template: str = Field(
        title="페이지 경로",
        default="수업정리/{과목}/{날짜}",
        min_length=1,
        max_length=200,
        description=(
            "부모 페이지 아래 경로. '/'로 하위 페이지를 나누고 마지막 칸이 새 페이지 제목. "
            "{이름}은 저장한 기록의 필드 라벨 또는 key 값({오늘}은 오늘 날짜)"
        ),
    )
    collection: str | None = Field(
        title="경로 값을 읽을 기록",
        default=None,
        description="경로 값을 읽을 기록의 컬렉션 키. null이면 첫 기록 후보",
    )

    @field_validator("parent_page_id")
    @classmethod
    def _page_id(cls, value: str) -> str:
        if value.strip() and notion.parse_page_id(value) is None:
            raise ValueError("노션 페이지 id(32자리) 또는 페이지 URL을 넣어 주세요.")
        return value.strip()


def render_path(template: str, variables: dict[str, str]) -> list[str]:
    """'수업정리/{과목}/{날짜}' → ['수업정리', '자료구조', '2026-12-02']. 없는 값은 '미정'."""
    parts: list[str] = []
    for raw in template.split("/"):
        part = _VARIABLE.sub(lambda m: variables.get(m.group(1).strip()) or MISSING_VALUE, raw)
        part = part.strip()
        if part:
            parts.append(part[:100])
    return parts


def _text(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return "" if value is None else str(value)


def _record_data(ctx: RunContext, data: dict[str, Any], key: str | None) -> tuple[str, dict]:
    """경로 값을 읽을 기록: 이번에 저장한 기록 → 없으면 남은 후보. (컬렉션 key, data)."""
    saved = set(data.get(DataKey.SAVED_RECORD_IDS) or [])
    if key and saved:
        for row in ctx.query_records(key, limit=50):
            if row.id in saved:
                return key, row.data
    for raw in reversed(data.get(DataKey.RECORDS) or []):
        candidate = RecordCandidate.model_validate(
            raw.model_dump() if isinstance(raw, RecordCandidate) else raw
        )
        if key is None or candidate.collection == key:
            return candidate.collection, candidate.data
    return key or "", {}


def path_variables(ctx: RunContext, data: dict[str, Any], key: str | None) -> dict[str, str]:
    collection, values = _record_data(ctx, data, key)
    variables = {"오늘": ctx.now_local.date().isoformat()}
    view = ctx.get_collection(collection) if collection else None
    labels = {f.key: f.label for f in view.spec.fields} if view else {}
    for field_key, value in values.items():
        text = _text(value)
        variables[field_key] = text
        if field_key in labels:
            variables[labels[field_key]] = text
    return variables


@register_block
class NotionExport(Block[NotionExportConfig]):
    name = "notion_export"
    description = (
        "요약('summary')을 노션 페이지로 만든다(enabled=false가 기본). 부모 페이지(parent_page_id) "
        "아래 path_template 경로(예: '수업정리/{과목}/{날짜}', {이름}=저장한 기록의 필드 라벨)로 "
        "하위 페이지를 찾거나 만들고 요약을 표·목록 블록으로 넣는다. 토큰은 서버 환경변수 "
        "NOTION_TOKEN. 실패해도 실행은 성공으로 두고 푸시로 알린다. save_records 다음에 쓴다."
    )
    config_schema = NotionExportConfig
    input_keys = (DataKey.PUSH,)
    output_keys = (NOTION_PAGES, DataKey.PUSH)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: NotionExportConfig
    ) -> dict[str, Any]:
        summary = data.get(DataKey.SUMMARY)
        if not config.enabled or not isinstance(summary, str) or not summary.strip():
            return {}
        path = render_path(config.path_template, path_variables(ctx, data, config.collection))
        if not path:
            path = [ctx.now_local.date().isoformat()]
        try:
            page = await self._export(config, path, summary)
        except notion.NotionError as exc:
            logger.warning("노션 내보내기 실패(agent=%s): %s", ctx.agent_id, exc)
            result = {"status": "failed", "path": "/".join(path), "reason": str(exc)}
            push = PushItem(
                title="노션으로 보내지 못했어요",
                body=f"요약은 앱에 저장했어요. {exc}",
                deeplink=None,
            )
            pushes = [*data.get(DataKey.PUSH, []), push.model_dump()]
            return {NOTION_PAGES: [*data.get(NOTION_PAGES, []), result], DataKey.PUSH: pushes}
        result = {"status": "created", "path": "/".join(path), "url": page.get("url")}
        return {NOTION_PAGES: [*data.get(NOTION_PAGES, []), result]}

    async def _export(
        self, config: NotionExportConfig, path: list[str], summary: str
    ) -> dict[str, Any]:
        token = notion.get_notion_settings().token()
        if token is None:
            raise notion.NotionError("서버에 NOTION_TOKEN이 설정되지 않았어요.")
        parent = notion.parse_page_id(config.parent_page_id)
        if parent is None:
            raise notion.NotionError("노션 부모 페이지(parent_page_id)를 설정해 주세요.")
        async with notion.make_client(token) as http:
            client = notion.NotionClient(http)
            folder = await client.ensure_path(parent, path[:-1])
            return await client.create_page(folder, path[-1], notion.markdown_to_blocks(summary))
