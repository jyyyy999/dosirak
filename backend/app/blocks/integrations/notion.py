"""노션 공식 API(사용자가 만든 통합 토큰)로 페이지를 만든다. 스크래핑이 아니라 공개 REST API다.

- 토큰: 환경변수 NOTION_TOKEN(노션 '내부 통합' 시크릿). 부모 페이지를 그 통합에 공유해야 한다.
- 경로 "수업정리/자료구조/2026-12-02"는 부모 페이지 아래 하위 페이지를 이름으로 찾고 없으면 만든다.
  마지막 칸이 새로 만드는 요약 페이지의 제목이다.
- 요약(마크다운 비슷한 글)은 제목·목록·번호 목록·표·문단 블록으로 바꾼다.
- 테스트는 make_client를 바꿔 httpx.MockTransport로 응답을 흉내 낸다(실제 네트워크 금지).
"""

import re
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

import httpx
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"
MAX_RICH_TEXT = 2000  # rich_text 한 덩어리 최대 글자 수
MAX_CHILDREN = 100  # 요청 한 번에 넣을 수 있는 블록 수
TIMEOUT_SECONDS = 30.0

_PAGE_ID = re.compile(r"([0-9a-fA-F]{32})|([0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12})")


class NotionError(Exception):
    """노션 호출 실패. 메시지는 사용자에게 보여줄 수 있는 한국어."""


class NotionSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    notion_token: SecretStr | None = None

    def token(self) -> str | None:
        if self.notion_token is None:
            return None
        return self.notion_token.get_secret_value().strip() or None


@lru_cache
def get_notion_settings() -> NotionSettings:
    return NotionSettings()


def parse_page_id(value: str) -> str | None:
    """페이지 id 또는 노션 페이지 URL에서 32자리 id(하이픈 없이)를 꺼낸다."""
    found = _PAGE_ID.findall(value.strip())
    if not found:
        return None
    plain, dashed = found[-1]
    return (plain or dashed).replace("-", "").lower()


def make_client(token: str, transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    """노션 API 클라이언트. 테스트는 transport(httpx.MockTransport)를 넣는다."""
    return httpx.AsyncClient(
        base_url=NOTION_API,
        timeout=TIMEOUT_SECONDS,
        transport=transport,
        headers={
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        },
    )


# ---------------------------------------------------------------------------
# 글 → 노션 블록(순수 함수)
# ---------------------------------------------------------------------------

_BOLD = re.compile(r"(\*\*[^*]+\*\*)")
_NUMBERED = re.compile(r"^\d+[.)]\s+")
_BULLET = re.compile(r"^[-*•]\s+")
_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")


def rich_text(text: str) -> list[dict[str, Any]]:
    """**굵게**를 살리고 2000자 단위로 나눈 rich_text 목록."""
    items: list[dict[str, Any]] = []
    for piece in _BOLD.split(text):
        if not piece:
            continue
        bold = piece.startswith("**") and piece.endswith("**") and len(piece) > 4
        content = piece[2:-2] if bold else piece
        for start in range(0, len(content), MAX_RICH_TEXT):
            item: dict[str, Any] = {
                "type": "text",
                "text": {"content": content[start : start + MAX_RICH_TEXT]},
            }
            if bold:
                item["annotations"] = {"bold": True}
            items.append(item)
    return items


def _block(kind: str, text: str) -> dict[str, Any]:
    return {"object": "block", "type": kind, kind: {"rich_text": rich_text(text)}}


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table(lines: list[str]) -> dict[str, Any]:
    rows = [_cells(line) for line in lines if not _TABLE_SEPARATOR.match(line.strip())]
    width = max(len(row) for row in rows)
    return {
        "object": "block",
        "type": "table",
        "table": {
            "table_width": width,
            "has_column_header": True,
            "has_row_header": False,
            "children": [
                {
                    "object": "block",
                    "type": "table_row",
                    "table_row": {
                        "cells": [rich_text(cell) for cell in row + [""] * (width - len(row))]
                    },
                }
                for row in rows
            ],
        },
    }


def markdown_to_blocks(text: str) -> list[dict[str, Any]]:
    """요약 글을 노션 블록 목록으로. 지원: #·##·### 제목, -·* 목록, 1. 번호, | 표 |, 문단."""
    blocks: list[dict[str, Any]] = []
    table: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("|"):
            table.append(line)
            continue
        if table:
            blocks.append(_table(table))
            table = []
        if not line:
            continue
        if line.startswith("### "):
            blocks.append(_block("heading_3", line[4:]))
        elif line.startswith("## "):
            blocks.append(_block("heading_2", line[3:]))
        elif line.startswith("# "):
            blocks.append(_block("heading_1", line[2:]))
        elif _BULLET.match(line):
            blocks.append(_block("bulleted_list_item", _BULLET.sub("", line)))
        elif _NUMBERED.match(line):
            blocks.append(_block("numbered_list_item", _NUMBERED.sub("", line)))
        else:
            blocks.append(_block("paragraph", line))
    if table:
        blocks.append(_table(table))
    return blocks


def _batches(items: list[dict[str, Any]]) -> Iterator[list[dict[str, Any]]]:
    for start in range(0, len(items), MAX_CHILDREN):
        yield items[start : start + MAX_CHILDREN]


# ---------------------------------------------------------------------------
# API 호출
# ---------------------------------------------------------------------------


def _title(title: str) -> dict[str, Any]:
    return {"title": {"title": [{"type": "text", "text": {"content": title[:MAX_RICH_TEXT]}}]}}


class NotionClient:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise NotionError(f"노션에 연결하지 못했어요({type(exc).__name__}).") from exc
        if response.status_code in (401, 403):
            raise NotionError("노션 토큰이 올바르지 않거나 페이지 권한이 없어요.")
        if response.status_code == 404:
            raise NotionError(
                "노션 부모 페이지를 찾을 수 없어요. 통합에 페이지를 공유했는지 확인해 주세요."
            )
        if response.status_code >= 400:
            raise NotionError(f"노션 요청이 실패했어요(HTTP {response.status_code}).")
        body: dict[str, Any] = response.json()
        return body

    async def find_child_page(self, parent_id: str, title: str) -> str | None:
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {"page_size": 100}
            if cursor:
                params["start_cursor"] = cursor
            body = await self._request("GET", f"/blocks/{parent_id}/children", params=params)
            for item in body.get("results", []):
                if item.get("type") == "child_page" and (
                    item.get("child_page", {}).get("title", "").strip() == title
                ):
                    return str(item["id"])
            if not body.get("has_more"):
                return None
            cursor = body.get("next_cursor")

    async def create_page(
        self, parent_id: str, title: str, children: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        batches = list(_batches(children or []))
        payload: dict[str, Any] = {"parent": {"page_id": parent_id}, "properties": _title(title)}
        if batches:
            payload["children"] = batches[0]
        page = await self._request("POST", "/pages", json=payload)
        for batch in batches[1:]:
            await self._request("PATCH", f"/blocks/{page['id']}/children", json={"children": batch})
        return page

    async def ensure_path(self, root_id: str, folders: list[str]) -> str:
        """root 아래로 folders 이름의 하위 페이지를 차례로 찾거나 만들고 마지막 id를 돌려준다."""
        current = root_id
        for name in folders:
            found = await self.find_child_page(current, name)
            current = found or str((await self.create_page(current, name))["id"])
        return current
