"""서버와 모바일이 공동 문장 스냅샷을 사용한다."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from app.blocks import load_blocks
from app.compose.cards import CollectionLabels, card_summary, input_summary
from app.compose.service import build_cards
from app.engine.block import AgentConfig
from app.routers.blocks import block_metadata
from tests.compose.cases import WATER

SNAPSHOTS = json.loads(Path(__file__).with_name("card_summaries.json").read_text(encoding="utf-8"))
COLLECTIONS = [CollectionLabels.model_validate(c) for c in SNAPSHOTS["collections"]]


@dataclass
class NotifyMeta:
    display_name: str = "알림"
    description: str = "알림을 보냅니다."
    text_templates: list[str] = field(default_factory=lambda: ["title_template"])


@pytest.fixture(scope="module", autouse=True)
def registered_blocks() -> None:
    load_blocks()


@pytest.mark.parametrize("case", SNAPSHOTS["cases"], ids=lambda case: case["name"])
def test_card_summary_matches_mobile(case: dict[str, Any]) -> None:
    block = case["block"]
    meta = None
    if block == "notify":
        meta = NotifyMeta()
    elif block != "unknown":
        meta = block_metadata(block)
    assert (
        card_summary(
            case["config"],
            meta,
            COLLECTIONS,
            block=block,
            record_source=case.get("record_source"),
            cron=case.get("cron"),
        )
        == case["expected"]
    )


def test_only_consecutive_input_steps_are_grouped() -> None:
    text = {"block": "text_input", "config": {"max_chars": 400}}
    extract = {"block": "llm_extract", "config": {"collection": "water"}}
    save = {"block": "save_records", "config": {}}
    other = {"block": "condition", "config": {"rules": []}}
    steps = [text, extract, other, save, text, extract, save, text, extract, save, text, extract]
    config = AgentConfig.model_validate(
        {"name": "음성 기록", "steps": steps, "outputs": [save], "collections": [WATER]}
    )
    before = config.model_dump()
    cards = build_cards(config, config.collections)
    assert [c.block for c in cards] == [
        "text_input",
        "llm_extract",
        "condition",
        "save_records",
        "text_input",
        "text_input",
        "text_input",
        "llm_extract",
        "save_records",
    ]
    for card in cards[4:6]:
        assert card.display_name == "기록 입력"
        assert (
            card.summary
            == input_summary("water", COLLECTIONS)
            == "말로 기록하기 → 물 마시기(시각, 잔 수)"
        )
        assert [child.block for child in card.ingredients or []] == [
            "text_input",
            "llm_extract",
            "save_records",
        ]
    assert [i for i, card in enumerate(cards) if card.ingredients] == [4, 5]
    assert config.model_dump() == before
