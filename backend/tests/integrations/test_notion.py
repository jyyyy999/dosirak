"""notion_export 블록과 노션 클라이언트. 노션 API는 httpx.MockTransport로 흉내 낸다."""

from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from app.blocks.integrations import notion
from app.blocks.integrations.notion_export import NotionExport, render_path
from app.blocks.media.keys import NOTION_PAGES
from app.engine.block import RunContext
from app.schemas.data import DataKey, RecordCandidate
from tests.integrations.helpers import PARENT, FakeNotion
from tests.media.helpers import template_ctx


@pytest.fixture
def fake_notion(monkeypatch: pytest.MonkeyPatch) -> FakeNotion:
    fake = FakeNotion()
    settings = notion.NotionSettings(_env_file=None, notion_token="secret-token")  # type: ignore[call-arg]
    monkeypatch.setattr(notion, "get_notion_settings", lambda: settings)
    original = notion.make_client
    transport = httpx.MockTransport(fake.handler)  # 실제 네트워크·프록시를 쓰지 않는다
    monkeypatch.setattr(notion, "make_client", lambda token: original(token, transport))
    return fake


SUMMARY = (
    "## 핵심 개념\n"
    "| 개념 | 설명 |\n|---|---|\n| 스택(Stack) | **LIFO** 구조 |\n| 큐(Queue) | FIFO |\n"
    "## 교수님 강조\n- ⭐ 스택 오버플로\n## 예상문제\n1. 스택과 큐의 차이는?\n마무리 문단"
)


def lecture_data(course: str = "기타") -> dict[str, Any]:
    return {
        DataKey.SUMMARY: SUMMARY,
        DataKey.RECORDS: [
            RecordCandidate(
                collection="lecture_notes",
                data={"date": "2026-12-02", "course": course, "summary": "요약"},
            )
        ],
    }


async def export(ctx: RunContext, data: dict[str, Any], **config: Any) -> Any:
    block = NotionExport()
    base = {"enabled": True, "parent_page_id": PARENT, "collection": "lecture_notes"}
    return await block.run(ctx, data, block.parse_config({**base, **config}))


# --- 순수 함수 ----------------------------------------------------------------------


def test_markdown_to_blocks() -> None:
    blocks = notion.markdown_to_blocks(SUMMARY)
    assert [b["type"] for b in blocks] == [
        "heading_2", "table", "heading_2", "bulleted_list_item", "heading_2",
        "numbered_list_item", "paragraph",
    ]  # fmt: skip
    table = blocks[1]["table"]
    assert table["table_width"] == 2 and table["has_column_header"] is True
    rows = [
        ["".join(part["text"]["content"] for part in cell) for cell in row["table_row"]["cells"]]
        for row in table["children"]
    ]
    assert rows == [["개념", "설명"], ["스택(Stack)", "LIFO 구조"], ["큐(Queue)", "FIFO"]]
    bold = table["children"][1]["table_row"]["cells"][1][0]
    assert bold["annotations"] == {"bold": True}
    assert blocks[3]["bulleted_list_item"]["rich_text"][0]["text"]["content"] == "⭐ 스택 오버플로"


def test_rich_text_is_split_at_2000_chars() -> None:
    parts = notion.rich_text("가" * 4500)
    assert [len(p["text"]["content"]) for p in parts] == [2000, 2000, 500]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (PARENT, PARENT),
        ("01234567-89ab-cdef-0123-456789abcdef", PARENT),
        (f"https://www.notion.so/me/수업-{PARENT}?pvs=4", PARENT),
        ("not-a-page", None),
    ],
)
def test_parse_page_id(value: str, expected: str | None) -> None:
    assert notion.parse_page_id(value) == expected


def test_render_path() -> None:
    variables = {"과목": "자료구조", "날짜": "2026-12-02"}
    assert render_path("수업정리/{과목}/{날짜}", variables) == [
        "수업정리",
        "자료구조",
        "2026-12-02",
    ]
    assert render_path("/{없음}//{날짜} 강의/", variables) == ["미정", "2026-12-02 강의"]


def test_config_rejects_bad_page_id() -> None:
    with pytest.raises(ValueError, match="페이지"):
        NotionExport().parse_config({"enabled": True, "parent_page_id": "abc"})


# --- 블록 ---------------------------------------------------------------------------


async def test_disabled_does_nothing(db: Session, fake_notion: FakeNotion) -> None:
    ctx = template_ctx(db, "lecture_summary")
    block = NotionExport()
    assert await block.run(ctx, lecture_data(), block.parse_config({})) == {}
    assert fake_notion.requests == []


async def test_creates_path_pages_and_summary(db: Session, fake_notion: FakeNotion) -> None:
    ctx = template_ctx(db, "lecture_summary")
    out = await export(ctx, lecture_data())
    assert out[NOTION_PAGES] == [
        {"status": "created", "path": "수업정리/기타/2026-12-02", "url": "https://notion.so/page-3"}
    ]
    assert fake_notion.created_titles() == ["수업정리", "기타", "2026-12-02"]
    *_, (_, _, page) = fake_notion.posts()
    assert page["parent"] == {"page_id": "page-2"}
    assert [b["type"] for b in page["children"]][:2] == ["heading_2", "table"]
    assert DataKey.PUSH not in out


async def test_reuses_existing_folders(db: Session, fake_notion: FakeNotion) -> None:
    ctx = template_ctx(db, "lecture_summary")
    for i in range(120):  # 100개 넘는 하위 페이지 → 다음 페이지까지 찾는다
        fake_notion.page(PARENT, f"다른 페이지 {i}")
    folder = fake_notion.page(PARENT, "수업정리")
    fake_notion.page(folder, "자료구조")
    out = await export(ctx, lecture_data("자료구조"))
    assert out[NOTION_PAGES][0]["status"] == "created"
    assert fake_notion.created_titles() == ["2026-12-02"]  # 폴더는 새로 만들지 않음
    gets = [r for r in fake_notion.requests if r[0] == "GET"]
    assert len(gets) == 3  # 부모 1·2페이지 + 수업정리


async def test_long_summary_is_sent_in_batches(db: Session, fake_notion: FakeNotion) -> None:
    ctx = template_ctx(db, "lecture_summary")
    data = lecture_data()
    data[DataKey.SUMMARY] = "\n".join(f"- 항목 {i}" for i in range(250))
    await export(ctx, data)
    *_, (_, _, page) = fake_notion.posts()
    patches = [r for r in fake_notion.requests if r[0] == "PATCH"]
    assert len(page["children"]) == 100
    assert [len(body["children"]) for _, _, body in patches] == [100, 50]


async def test_uses_saved_record_values_for_path(db: Session, fake_notion: FakeNotion) -> None:
    ctx = template_ctx(db, "lecture_summary")
    (record_id,) = ctx.add_records(
        "lecture_notes", [{"date": "2026-11-30", "course": "기타", "summary": "저장된 요약"}]
    )
    data = {DataKey.SUMMARY: "요약", DataKey.SAVED_RECORD_IDS: [record_id], DataKey.RECORDS: []}
    out = await export(ctx, data, path_template="강의/{날짜}-{course}")
    assert out[NOTION_PAGES][0]["path"] == "강의/2026-11-30-기타"


@pytest.mark.parametrize(
    ("status", "reason"), [(401, "토큰"), (404, "부모 페이지"), (500, "HTTP 500")]
)
async def test_api_failure_keeps_run_alive_and_pushes(
    db: Session, fake_notion: FakeNotion, status: int, reason: str
) -> None:
    ctx = template_ctx(db, "lecture_summary")
    fake_notion.status = status
    data = {**lecture_data(), DataKey.PUSH: [{"title": "기존", "body": "", "deeplink": None}]}
    out = await export(ctx, data)
    (result,) = out[NOTION_PAGES]
    assert result["status"] == "failed" and reason in result["reason"]
    assert [p["title"] for p in out[DataKey.PUSH]] == ["기존", "노션으로 보내지 못했어요"]


async def test_missing_token_or_parent(
    db: Session, fake_notion: FakeNotion, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = template_ctx(db, "lecture_summary")
    out = await export(ctx, lecture_data(), parent_page_id="")
    assert "parent_page_id" in out[NOTION_PAGES][0]["reason"]
    empty = notion.NotionSettings(_env_file=None, notion_token=None)  # type: ignore[call-arg]
    monkeypatch.setattr(notion, "get_notion_settings", lambda: empty)
    out = await export(ctx, lecture_data())
    assert "NOTION_TOKEN" in out[NOTION_PAGES][0]["reason"]
    assert fake_notion.requests == []


async def test_network_error_is_reported(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = notion.NotionSettings(_env_file=None, notion_token="t")  # type: ignore[call-arg]
    monkeypatch.setattr(notion, "get_notion_settings", lambda: settings)

    def broken(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    original = notion.make_client
    transport = httpx.MockTransport(broken)
    monkeypatch.setattr(notion, "make_client", lambda token: original(token, transport))
    ctx = template_ctx(db, "lecture_summary")
    out = await export(ctx, lecture_data())
    assert "연결하지 못했어요" in out[NOTION_PAGES][0]["reason"]
