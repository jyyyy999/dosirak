"""integrations 테스트 도우미: 메모리 노션 API(httpx.MockTransport 처리기)."""

import json
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.blocks.integrations import notion

PARENT = "0123456789abcdef0123456789abcdef"


@dataclass
class FakeNotion:
    """노션 페이지 트리를 메모리에 두고 /blocks/{id}/children, /pages 요청에 답한다."""

    children: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    requests: list[tuple[str, str, Any]] = field(default_factory=list)
    status: int | None = None  # 넣으면 모든 요청이 이 상태 코드로 실패
    page_size: int = 100

    def page(self, parent: str, title: str) -> str:
        page_id = f"page-{sum(len(v) for v in self.children.values()) + 1}"
        self.children.setdefault(parent, []).append(
            {"type": "child_page", "id": page_id, "child_page": {"title": title}}
        )
        return page_id

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, request.url.path, body))
        assert request.headers["Authorization"] == "Bearer secret-token"
        assert request.headers["Notion-Version"] == notion.NOTION_VERSION
        if self.status is not None:
            return httpx.Response(self.status, json={"message": "fail"})
        path = request.url.path.removeprefix("/v1")
        if request.method == "GET" and path.endswith("/children"):
            parent = path.split("/")[2]
            items = self.children.get(parent, [])
            start = int(request.url.params.get("start_cursor") or 0)
            page = items[start : start + self.page_size]
            more = start + self.page_size < len(items)
            return httpx.Response(
                200,
                json={
                    "results": page,
                    "has_more": more,
                    "next_cursor": str(start + self.page_size),
                },
            )
        if request.method == "POST" and path == "/pages":
            parent = body["parent"]["page_id"]
            title = body["properties"]["title"]["title"][0]["text"]["content"]
            page_id = self.page(parent, title)
            return httpx.Response(200, json={"id": page_id, "url": f"https://notion.so/{page_id}"})
        if request.method == "PATCH" and path.endswith("/children"):
            return httpx.Response(200, json={"results": []})
        return httpx.Response(400, json={"message": "unexpected"})

    def created_titles(self) -> list[str]:
        return [b["properties"]["title"]["title"][0]["text"]["content"] for m, p, b in self.posts()]

    def posts(self) -> list[tuple[str, str, Any]]:
        return [r for r in self.requests if r[0] == "POST"]
