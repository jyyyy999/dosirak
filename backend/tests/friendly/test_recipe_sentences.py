"""레시피마다 설정 문장이 자연스러운지 고정한다.

- 모든 레시피 문장을 글로 바꾼 결과를 스냅숏으로 고정한다.
- 내부 실행 트리거(계획 재생성·데이터 변경)는 문장에 없다.
- 빈칸은 실제 설정 값을 가리키고(None 아님), 원시 값(True/False/None/영문 키)이 글에 없다.
"""

import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.blocks import load_blocks
from app.engine.block import AgentConfig
from app.friendly.sentence import Builder, Slot, build_sentence, plain_text, slot_label
from app.templates import load_template
from tests.editor.helpers import create_agent

load_blocks()
TEMPLATES = sorted(p.stem for p in (Path(__file__).parents[2] / "app" / "templates").glob("*.json"))

SNAPSHOTS: dict[str, str] = {
    "assignment_notice": (
        "직접 입력할 때 입력한 글을 최대 4,000자까지 정리해요. "
        "입력에서 과제 공지에 담을 값을 읽어요. "
        "읽은 과제를 과제 공지에 저장하고, 저장하기 전에 확인을 받아요."
    ),
    "class_alarm": (
        "수업 시작 전(과목마다 정한 시간)과 과제 마감 24시간·1시간 전에 알리고, "
        "08:00에 오늘 브리핑을 보내요(주말엔 쉬어요)."
    ),
    "lecture_summary": (
        "직접 입력할 때 녹음을 최대 180분까지 글로 옮겨요. "
        "긴 글을 녹음 시간 기준으로 녹음 20분 또는 6,000자씩 나눠요. "
        "받은 글을 시험 공부에 쓸 만큼 자세히 공부 노트처럼 간결하게 요약해요. "
        "요약한 내용을 강의 노트 기록의 요약 항목에 저장해요. "
        "확인한 내용을 냉장고에 저장하고, 저장하기 전에 확인하지 않아요. "
        "정리한 내용을 노션 수업정리/{과목}/{날짜} 페이지로 보내지 않아요."
    ),
    "ledger": (
        "직접 입력할 때 결제 문자에서 거래를 읽어요. "
        "자동으로 찾은 카드사 명세서 파일에서 거래를 읽어요. "
        "영수증 사진에서 거래를 읽어요. "
        "거래를 식비·카페·교통·쇼핑·구독·생활·문화·의료·교육·기타 중 하나로 나누고, "
        "규칙으로 못 정하면 AI가 골라요. "
        "분류한 거래를 저장하고, 저장하기 전에 확인을 받아요. "
        "매주 일요일 21:00에 이번 주 지출을 정리해 상위 가맹점 5곳을 보여주고, 지난주와 비교해요. "
        "한 달 예산 500,000원의 80%·100%에 도달하면 알려줘요."
    ),
    "memo": "직접 입력할 때 말로 메모에 기록하기.",
    "reflection": (
        "직접 입력할 때 말로 하루 회고에 기록하기. "
        "매일 22:30에 '오늘 하루 어땠어?'를 알려줘요. "
        "매주 일요일 22:00에 한 주 동안의 하루 회고 기록을 모아서 알려줘요."
    ),
    "subscription": (
        "최근 200일 동안 3회 이상 반복된 결제를 찾아 구독에 모아요. "
        "구독의 다음 결제일 1일 전 21:00에 '내일 {서비스명} 결제일이에요'라고 알려줘요. "
        "매달 1일 09:00에 한 달 동안의 구독 기록을 모아서 알려줘요."
    ),
    "supplement": (
        "매일 08:00에 '아침 영양제'를 알려줘요. "
        "매주 일요일 21:00에 한 주 동안의 복용 기록을 모아서 알려줘요."
    ),
    "todo": (
        "직접 입력할 때 말로 할 일에 기록하기. "
        "할 일 기록에서 모든 것을 10분 전과 마감 시각에 알려주고, "
        "완료 체크 전까지 30분·60분·180분·다음날 08:00에 다시 알려줘요. "
        "23:00~07:30에는 알림을 미뤄요."
    ),
    "workout": (
        "직접 입력할 때 말로 운동 기록에 기록하기. "
        "매주 일요일 21:00에 한 주 동안의 운동 기록을 모아서 알려줘요."
    ),
}
# 글에 보여도 되는 영문(사용자 용어).
ALLOWED_LATIN = {"AI"}
# 값이 None이어도 되는 빈칸: None 자체가 사용자가 고를 수 있는 뜻(자동 감지)을 가진다.
NULLABLE_SLOTS = {("csv_parse", "card_company")}
_AWKWARD = ("켜기", "끄기", "비어 있음", "선택 안 됨", "기록 기록", "직접 설정된 시간")


def recipe_text(template: str) -> str:
    config = AgentConfig.model_validate(load_template(template))
    fridge = {c.key: c for c in config.collections}
    return plain_text(build_sentence(config, fridge).parts, fridge)


def test_every_recipe_has_a_snapshot() -> None:
    assert sorted(SNAPSHOTS) == TEMPLATES


@pytest.mark.parametrize("template", TEMPLATES)
def test_recipe_sentence_snapshot(template: str) -> None:
    assert recipe_text(template) == SNAPSHOTS[template]


@pytest.mark.parametrize("template", TEMPLATES)
def test_recipe_sentence_has_no_raw_values(template: str) -> None:
    text = recipe_text(template)
    without_placeholders = re.sub(r"\{[^}]*\}", "", text)
    assert set(re.findall(r"[A-Za-z_]+", without_placeholders)) <= ALLOWED_LATIN, text
    for word in ("True", "False", "None", *_AWKWARD):
        assert word not in text, (word, text)


@pytest.mark.parametrize("template", TEMPLATES)
def test_internal_triggers_are_not_in_sentence(template: str) -> None:
    config = AgentConfig.model_validate(load_template(template))
    hidden = {
        i
        for i, t in enumerate(config.triggers)
        if getattr(t, "internal", False) or t.type == "data_changed"
    }
    sentence = build_sentence(config, {c.key: c for c in config.collections})
    shown = {p.path[1] for p in sentence.parts if hasattr(p, "path") and p.path[0] == "triggers"}
    assert not hidden & shown
    text = recipe_text(template)
    assert "바뀔 때" not in text and "00:05" not in text and "00:10" not in text


def test_recipe_data_changed_and_plan_triggers_are_marked_internal() -> None:
    """레시피의 데이터 변경·자정 무렵 계획 재생성 트리거에는 internal 표시가 있다."""
    for template in TEMPLATES:
        for trigger in load_template(template)["triggers"]:
            if trigger["type"] == "data_changed" or (
                trigger["type"] == "schedule" and trigger["cron"].split()[1] == "0"
            ):
                assert trigger.get("internal") is True, (template, trigger)


@pytest.mark.parametrize("template", TEMPLATES)
def test_slot_values_point_to_real_config_values(
    client: TestClient, auth_headers: dict[str, str], template: str
) -> None:
    """HTTP 문장 응답의 모든 빈칸이 실제 값(None 아님)을 가리킨다."""
    agent = create_agent(client, auth_headers, template)
    config = client.get(f"/agents/{agent['id']}", headers=auth_headers).json()["config"]
    response = client.get(f"/agents/{agent['id']}/sentence", headers=auth_headers)
    assert response.status_code == 200, response.text
    for part in response.json()["parts"]:
        if "slot" not in part:
            continue
        path: list[Any] = part["path"]
        block = None
        if path[0] in ("steps", "outputs") and path[2] == "config":
            block = config[path[0]][path[1]]["block"]
        if (block, path[-1]) in NULLABLE_SLOTS:
            continue
        assert part.get("value") is not None, (template, path)


def test_bool_slot_reads_as_sentence() -> None:
    part = Builder({}).slot("values", ["x"], True, {"type": "boolean", "title": "아침 브리핑"})
    assert part.slot.options is not None
    assert [(o.value, o.label) for o in part.slot.options] == [(True, "켜요"), (False, "꺼요")]
    slot = Slot(kind="values", title="아침 브리핑")
    assert slot_label(slot, True) == "켜요" and slot_label(slot, False) == "꺼요"


def test_briefing_off_hides_weekend_part() -> None:
    config = load_template("class_alarm")
    config["steps"][0]["config"]["briefing_enabled"] = False
    agent = AgentConfig.model_validate(config)
    text = plain_text(build_sentence(agent, {}).parts)
    assert text.endswith("08:00에 오늘 브리핑을 보내지 않아요.")
    assert "주말" not in text


def test_quoted_title_particle_follows_title() -> None:
    config = load_template("supplement")
    config["steps"][0]["config"]["schedules"][0]["title"] = "저녁 약"
    agent = AgentConfig.model_validate(config)
    fridge = {c.key: c for c in agent.collections}
    assert plain_text(build_sentence(agent, fridge).parts, fridge).startswith(
        "매일 08:00에 '저녁 약'을 알려줘요."
    )
