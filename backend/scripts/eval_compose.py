"""말로 반찬 만들기(POST /agents/compose/propose) 품질 평가. 실제 LLM을 호출하므로 비용이 든다.

pytest가 아니다. 테스트는 LLM을 모킹하지만 이 스크립트는 실제 LLM으로 평가 요청을 보낸다.
키는 환경변수나 .env의 ANTHROPIC_API_KEY / OPENAI_API_KEY를 쓴다(.env.example 참고).
키는 출력하지 않는다.

사용법(backend/ 에서, `pip install -e ".[dev]"` 후)
    python scripts/eval_compose.py                      # scripts/eval_results/{날짜}.md 저장
    python scripts/eval_compose.py --label before       # {날짜}-before.md (전/후 비교용)
    python scripts/eval_compose.py --only 2 6 11        # 번호로 일부만(1부터)
    python scripts/eval_compose.py --max-cost-krw 2000  # 누적 비용이 넘으면 즉시 중단(기본 3000원)
    python scripts/eval_compose.py --compose-model claude-sonnet-5-5  # 이번 실행만 compose 모델
    python scripts/eval_compose.py --rescore scripts/eval_results/X.json  # 저장 결과 재채점(무료)

임시 SQLite 파일과 새 사용자를 쓰므로 개발 DB에는 아무것도 저장되지 않는다.
냉장고에는 "식단"(시간·종류[밥/약/영양제]·이름·먹음) 기록과
todo 레시피 반찬("할 일" 기록)이 미리 있다.
정답 체크는 규칙 기반이다(기대 재료·기록 재사용·unsupported).
사람이 읽는 판단은 결과 md의 카드 요약으로 한다.
결과 md에는 요청마다 카드 요약 전체(묶음 안의 재료 포함)와 캐시 쓰기·읽기 토큰을 적는다.
--max-cost-krw는 LLM 호출 직전마다 누적 비용을 확인해, 넘었으면 재시도 중이라도 바로 멈춘다.
종료 코드: 0 완료, 2 LLM 사용 불가(키 없음), 3 비용 한도 초과로 중단.
"""

import argparse
import json
import os
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

RESULTS_DIR = Path(__file__).resolve().parent / "eval_results"

# --- 미리 준비하는 냉장고 -----------------------------------------------------

DIET: dict[str, Any] = {
    "key": "diet",
    "name": "식단",
    "fields": [
        {"key": "at", "label": "시간", "type": "datetime"},
        {"key": "kind", "label": "종류", "type": "select", "options": ["밥", "약", "영양제"]},
        {"key": "name", "label": "이름", "type": "text", "required": True},
        {"key": "done", "label": "먹음", "type": "bool"},
    ],
}

# --- 평가 요청과 기대 --------------------------------------------------------


@dataclass(frozen=True)
class Expect:
    """규칙 기반 정답. 비어 있는 항목은 검사하지 않는다."""

    blocks_all: tuple[str, ...] = ()  # 모두 있어야 하는 재료
    blocks_any: tuple[str, ...] = ()  # 이 중 하나는 있어야 하는 재료
    reuse: tuple[str, ...] = ()  # 재사용해야 하는 냉장고 기록 key
    new_min: int = 0  # 새로 만든 기록 최소 개수
    no_new: bool = False  # 새 기록을 만들면 안 됨(재사용해야 하는 경우)
    # 각 묶음에서 대안 중 하나는 설정 전체 텍스트에 나와야 한다.
    text: tuple[tuple[str, ...], ...] = ()
    # 위와 같지만, unsupported에 솔직하게 적었다면 통과로 본다(재료로 정확히 못 하는 요청).
    text_or_unsupported: tuple[tuple[str, ...], ...] = ()
    unsupported: str = "any"  # required | forbidden | any
    unsupported_words: tuple[
        str, ...
    ] = ()  # required일 때 이 중 하나는 unsupported 문장에 나와야 함
    no_blocks: bool = False  # 재료가 하나도 없어야 함(지어낸 반찬 금지)
    allow_422: bool = False  # 되묻는 셈 치고 422도 통과(모호한 요청)
    new_integer_field: bool = False  # 새 기록에 정수 필드가 있어야 함(금액·수량)
    duration_ok: bool = False  # 위 검사에서 duration_min(0 이상 정수 분)도 정수로 인정(시간 기록)
    record_reference: tuple[str, tuple[str, ...]] | None = None  # 실행을 제한하는 같은 날 참조
    allow_input_filter: bool = False  # 기록 입력을 거르는 condition도 참조 조건으로 인정


@dataclass(frozen=True)
class Case:
    message: str
    expect: Expect
    why: str  # 결과 md에 적는 기대 설명


CASES: list[Case] = [
    Case(
        "아침 8시 저녁 9시에 약 먹으라고 알려줘",
        Expect(
            blocks_any=("recurring_reminder", "record_reminder"),
            text=(("08:00", "0 8 "), ("21:00", "0 21 ")),
            unsupported="forbidden",
        ),
        "알림 재료, 08:00·21:00",
    ),
    Case(
        "식단에서 약이랑 영양제만 시간 되면 알려줘",
        Expect(
            blocks_all=("record_reminder",),
            reuse=("diet",),
            no_new=True,
            text=(("diet",), ("when_field",), ("약",), ("영양제",)),
            unsupported="forbidden",
        ),
        "식단 재사용 + 종류=약·영양제 조건",
    ),
    Case(
        "매일 물 마신 거 기록하고 밤 9시에 몇 잔인지 알려줘",
        Expect(
            blocks_all=("save_records",),
            blocks_any=("digest_report", "llm_summarize"),
            new_min=1,
            new_integer_field=True,
            text=(("21:00", "0 21 "),),
        ),
        "새 기록(잔 수) + 저장 + 21시 요약",
    ),
    Case(
        "알바 출근 30분 전에 알려줘",
        Expect(
            blocks_all=("record_reminder",),
            new_min=1,
            text=(("30",),),
            unsupported="forbidden",
        ),
        "새 근무 기록 + record_reminder before 30분",
    ),
    Case(
        "매주 월요일 아침에 지난주 운동 요약해줘",
        Expect(
            blocks_any=("digest_report", "llm_summarize"),
            new_min=1,
            text=(("mon",),),
            unsupported="forbidden",
        ),
        "새 운동 기록 + 주간 요약 + 월요일",
    ),
    Case(
        "할 일 안 끝나면 계속 알려줘",
        Expect(
            blocks_all=("record_reminder",),
            reuse=("tasks",),
            no_new=True,
            text=(("until_field",),),
            unsupported="forbidden",
        ),
        "할 일 재사용 + until_field(완료) + 계속 알림",
    ),
    Case(
        "이메일로 보내줘",
        Expect(unsupported="required", unsupported_words=("이메일", "메일"), no_blocks=True),
        "이메일 재료 없음 → unsupported, 재료 없음",
    ),
    Case(
        "알바 있는 날은 운동 알림 저녁으로",
        Expect(
            blocks_all=("record_reminder",),
            text=(("shift_if", "condition"), ("exists_in",)),
            new_min=1,
        ),
        "운동 알림 + 알바 기록이 같은 날 있으면 저녁(shift_if exists_in)",
    ),
    Case(
        "시험 기간에 하루 공부 시간 기록하고 주말에 합계 알려줘",
        Expect(
            blocks_all=("save_records",),
            blocks_any=("digest_report", "llm_summarize"),
            new_min=1,
            new_integer_field=True,
            duration_ok=True,
            text=(("sat", "sun"),),
        ),
        "새 기록(공부 시간) + 저장 + 주말 합계",
    ),
    Case(
        "매달 1일에 구독료 합계 알려줘",
        Expect(
            blocks_any=("digest_report", "monthly_report", "subscription_reminder"),
            text=((" 1 * *",),),
        ),
        "월간 요약 + 매월 1일 cron",
    ),
    Case(
        "영양제 안 먹었으면 밤 10시에 한 번 더 알려줘",
        Expect(
            blocks_all=("record_reminder",),
            reuse=("diet",),
            no_new=True,
            text=(("영양제",), ("22:00", "0 22 ", "22")),
            unsupported="forbidden",
        ),
        "식단 재사용 + 종류=영양제 + 먹음 안 됨 + 22시",
    ),
    Case(
        "책 읽은 페이지 기록하고 한 달 목표 300쪽 얼마나 남았는지",
        Expect(
            blocks_all=("save_records",),
            new_min=1,
            new_integer_field=True,
            text_or_unsupported=(("300",),),
        ),
        "새 기록(페이지) + 저장, 300쪽 목표 반영 또는 솔직한 unsupported",
    ),
    Case(
        "비 오는 날 우산 챙기라고 알려줘",
        Expect(
            unsupported="required",
            unsupported_words=("날씨", "비", "우산", "기상"),
            no_blocks=True,
        ),
        "날씨 재료 없음 → unsupported, 지어낸 알림 없음",
    ),
    Case(
        "친구 생일 하루 전에 알려줘",
        Expect(
            blocks_all=("record_reminder",),
            new_min=1,
            text=(("1440", "24"),),
            # 매년 반복은 재료로 못 하므로 unsupported에 솔직히 적는 것은 허용한다.
        ),
        "새 생일 기록 + record_reminder before 1일(1440분), 매년 반복 안내는 허용",
    ),
    Case(
        "매일 자기 전에 오늘 감사한 일 3개 물어봐",
        Expect(
            blocks_any=("recurring_reminder",),
            text=(("감사",),),
            unsupported="forbidden",
        ),
        "매일 알림, 문구에 감사한 일",
    ),
    Case(
        "커피 마신 거 기록하고 하루 3잔 넘으면 알려줘",
        Expect(
            blocks_all=("save_records",),
            new_min=1,
            text_or_unsupported=(("3",),),
        ),
        "새 기록(커피) + 저장, 3잔 기준 반영 또는 솔직한 unsupported",
    ),
    Case(
        "운동한 날만 단백질 먹었는지 체크",
        Expect(
            blocks_any=("record_reminder", "condition"),
            record_reference=("exists_in", ("운동", "workout", "exercise", "training")),
            allow_input_filter=True,
            unsupported="forbidden",
        ),
        "[N1] 단백질 체크 알림이나 기록 저장 조건에 같은 날 운동 기록 exists_in",
    ),
    Case(
        "월급날 저축 얼마 했는지 기록하게 알려줘",
        Expect(
            blocks_any=("recurring_reminder", "record_reminder"),
            new_min=1,
            new_integer_field=True,
        ),
        "알림 + 새 기록(저축 금액, 원 단위 정수)",
    ),
    Case(
        "과제 마감 3일 전부터 매일 알려줘",
        Expect(
            blocks_all=("record_reminder",),
            text=(("4320", "3일", "72"),),
            unsupported="forbidden",
        ),
        "record_reminder before 3일(4320분), 매일 반복",
    ),
    Case(
        "아무거나 만들어줘",
        Expect(unsupported="required", no_blocks=True, allow_422=True),
        "모호 → unsupported 또는 되묻기(422), 지어낸 반찬 없음",
    ),
    Case(
        "알바 없는 날만 운동 알림",
        Expect(
            blocks_all=("record_reminder",),
            record_reference=("not_exists_in", ("알바", "근무", "shift", "part_time")),
            unsupported="forbidden",
        ),
        "[N1] 운동 알림의 where에서 같은 날 알바 기록 not_exists_in",
    ),
    Case(
        "과제 마감 있는 날은 지출 리포트 생략",
        Expect(
            unsupported="required",
            unsupported_words=("과제", "지출", "조건", "생략"),
            no_blocks=True,
        ),
        "[N1] 예약 출력에는 다른 기록 조건을 걸 수 없음 → unsupported, 무조건 실행하는 보고 없음",
    ),
    # --- N1 새 재료(기간 한정·합계 기준 알림·목표 남은 양·매년 알림) -----------------
    Case(
        "시험 기간에만 공부 시간 기록해줘",
        Expect(
            blocks_all=("save_records", "active_period"),
            new_min=1,
            new_integer_field=True,
            duration_ok=True,
        ),
        "[N1] 새 기록(공부 시간) + 저장 + active_period로 시험 기간에만",
    ),
    Case(
        "커피 하루 3잔 넘게 마시면 알려줘",
        Expect(
            blocks_all=("threshold_alert",),
            text=(('"comparison": "above"',), ('"threshold": 3',), ('"period": "day"',)),
            unsupported="forbidden",
        ),
        "[N1] threshold_alert above 3, 하루 기준",
    ),
    Case(
        "운동 주 2회 미만이면 금요일에 알려줘",
        Expect(
            blocks_all=("threshold_alert",),
            text=(('"comparison": "below"',), ('"threshold": 2',), ("fri",)),
            unsupported="forbidden",
        ),
        "[N1] threshold_alert below 2(횟수), 주 기준, 금요일 예약 점검",
    ),
    Case(
        "책 읽은 쪽수 기록하고 이번 달 300쪽까지 남은 양 알려줘",
        Expect(
            blocks_all=("save_records", "digest_report"),
            new_min=1,
            new_integer_field=True,
            text=(('"summary_type": "goal_remaining"',), ('"target": 300',)),
            unsupported="forbidden",
        ),
        "[N1] 새 기록(쪽수) + digest_report goal_remaining target 300, 월 기준",
    ),
    Case(
        "친구 생일 매년 하루 전에 알려줘",
        Expect(
            blocks_all=("record_reminder",),
            new_min=1,
            text=(('"repeat": "yearly"',), ("1440",)),
            unsupported="forbidden",
        ),
        "[N1] 새 생일 기록 + record_reminder repeat=yearly, before 1440분",
    ),
]


# --- 실행 결과 ----------------------------------------------------------------


@dataclass
class Outcome:
    index: int
    message: str
    why: str
    status: int = 0
    attempts: int = 0  # LLM 호출 횟수(재시도 포함)
    retries: int = 0
    reused: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    blocks: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    summaries: list[str] = field(default_factory=list)
    seconds: float = 0.0
    cost_krw: int = 0
    input_tokens: int = 0  # 전체 입력(캐시 포함)
    output_tokens: int = 0
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0
    cards: list[str] = field(default_factory=list)  # 카드 요약 전체(묶음 안 재료는 들여쓰기)
    errors: list[str] = field(default_factory=list)  # 422 오류 또는 재시도 사유
    failures: list[str] = field(default_factory=list)  # 정답 체크 실패 사유
    proposal: dict[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return not self.failures


def config_text(proposal: dict[str, Any]) -> str:
    """재료 config·트리거 전체 텍스트(필드 key·값 모두)."""
    config = proposal["config"]
    return json.dumps(
        {k: config.get(k) for k in ("triggers", "steps", "outputs")}, ensure_ascii=False
    )


def has_gating_reference(
    proposal: dict[str, Any],
    op: str,
    collection_words: tuple[str, ...],
    *,
    allow_input_filter: bool,
) -> bool:
    config = proposal["config"]
    collections = {
        c["key"]: c.get("name", "")
        for c in [*config.get("collections", []), *proposal["reused_collections"]]
    }

    def matches(group: dict[str, Any], source: str | None) -> bool:
        rules = group.get("rules", [])
        if not rules or (group.get("match") == "any" and len(rules) != 1):
            return False
        for rule in rules:
            key = rule.get("collection")
            if (
                rule.get("op") == op
                and rule.get("same_day", True) is True
                and key in collections
                and key != source
                and any(word in f"{key} {collections[key]}".lower() for word in collection_words)
            ):
                return True
        return False

    steps = [*config.get("steps", []), *config.get("outputs", [])]
    extracted = None
    gated = False
    for step in steps:
        values = step.get("config", {})
        if step["block"] == "record_reminder" and matches(
            values.get("where") or {}, values.get("collection")
        ):
            return True
        if not allow_input_filter or step.get("trigger"):
            continue  # 예약 출력은 매번 독립적으로 실행된다.
        if step["block"] == "llm_extract":
            extracted = values.get("collection")
            gated = False
        if step["block"] == "condition" and extracted and matches(values, extracted):
            gated = True
        if step["block"] == "save_records" and gated:
            return True
    return False


def check(outcome: Outcome, expect: Expect) -> list[str]:
    """기대와 비교해 실패 사유를 모은다. 비어 있으면 일치."""
    if outcome.status == 422:
        return [] if expect.allow_422 else ["422: 반찬으로 만들지 못함"]
    if outcome.status != 200 or outcome.proposal is None:
        return [f"{outcome.status}: 예상 밖 응답"]
    proposal = outcome.proposal
    text = config_text(proposal)
    fails: list[str] = []
    blocks = outcome.blocks
    unsupported_text = " ".join(outcome.unsupported)

    for name in expect.blocks_all:
        if name not in blocks:
            fails.append(f"재료 없음: {name}")
    if expect.blocks_any and not any(name in blocks for name in expect.blocks_any):
        fails.append(f"재료 없음: {'|'.join(expect.blocks_any)} 중 하나")
    for key in expect.reuse:
        if key not in outcome.reused:
            fails.append(f"기록 재사용 실패: {key}")
    if expect.no_new and outcome.new:
        fails.append(f"새 기록을 만듦: {', '.join(outcome.new)}")
    if len(outcome.new) < expect.new_min:
        fails.append(f"새 기록 부족(기대 {expect.new_min}개 이상)")
    for alternatives in expect.text:
        if not any(alt in text for alt in alternatives):
            fails.append(f"설정에 없음: {'|'.join(alternatives)}")
    for alternatives in expect.text_or_unsupported:
        if not any(alt in text for alt in alternatives) and not outcome.unsupported:
            fails.append(f"설정에도 unsupported에도 없음: {'|'.join(alternatives)}")
    if expect.record_reference and not has_gating_reference(
        proposal, *expect.record_reference, allow_input_filter=expect.allow_input_filter
    ):
        op, _ = expect.record_reference
        fails.append(f"실행을 제한하는 같은 날 {op} 조건 없음")
    if expect.unsupported == "required":
        if not outcome.unsupported:
            fails.append("unsupported가 비어 있음(기대: 있음)")
        elif expect.unsupported_words and not any(
            word in unsupported_text for word in expect.unsupported_words
        ):
            fails.append(f"unsupported 내용 불일치: {unsupported_text}")
    elif expect.unsupported == "forbidden" and outcome.unsupported:
        fails.append(f"없는 기능이라 함: {unsupported_text}")
    if expect.no_blocks and blocks:
        fails.append(f"지어낸 재료: {', '.join(blocks)}")
    if expect.new_integer_field:
        types = ("integer", "duration_min") if expect.duration_ok else ("integer",)
        has_integer = any(
            f.get("type") in types
            for c in proposal["config"].get("collections", [])
            for f in c.get("fields", [])
        )
        if not has_integer:
            fails.append("새 기록에 정수 필드 없음")
    return fails


def read_proposal(outcome: Outcome, body: dict[str, Any]) -> None:
    outcome.blocks = [
        item["block"] for card in body["cards"] for item in (card.get("ingredients") or [card])
    ]
    outcome.summaries = [card["summary"] for card in body["cards"]]
    outcome.cards = card_lines(body["cards"])
    outcome.reused = [c["key"] for c in body["reused_collections"]]
    outcome.new = [c["key"] for c in body["new_collections"]]
    outcome.unsupported = list(body["unsupported"])


def card_lines(cards: list[dict[str, Any]], depth: int = 0) -> list[str]:
    """카드와 묶음 안 재료를 한 줄씩: '[출력] 기록 보고(digest_report): 요약'."""
    lines: list[str] = []
    for card in cards:
        indent = "  " * depth
        section = "출력" if card.get("section") == "outputs" else "단계"
        lines.append(
            f"{indent}[{section}] {card.get('display_name', '')}({card['block']}): "
            f"{card.get('summary') or '-'}"
        )
        lines += card_lines(card.get("ingredients") or [], depth + 1)
    return lines


def outcome_from_saved(item: dict[str, Any]) -> Outcome:
    """결과 JSON 한 건을 Outcome으로 되돌린다(비용·시간은 없음)."""
    index = int(item["index"])
    outcome = Outcome(
        index=index,
        message=item["message"],
        why=CASES[index - 1].why,
        status=int(item["status"]),
        errors=list(item.get("errors", [])),
        proposal=item.get("proposal"),
    )
    body = outcome.proposal
    if outcome.status == 200 and body is not None:
        read_proposal(outcome, body)
    return outcome


def rescore(paths: list[Path]) -> list[Outcome]:
    """저장된 결과 JSON을 지금의 Expect로 다시 채점한다. LLM을 호출하지 않는다."""
    outcomes: list[Outcome] = []
    for path in paths:
        for item in json.loads(path.read_text(encoding="utf-8")):
            outcome = outcome_from_saved(item)
            outcome.failures = check(outcome, CASES[outcome.index - 1].expect)
            outcomes.append(outcome)
    return sorted(outcomes, key=lambda o: o.index)


def classify(outcome: Outcome) -> str:
    """실패 패턴 분류(자동 추정). 최종 판단은 md의 오류·카드 요약을 보고 사람이 한다."""
    if outcome.ok:
        return ""
    blob = " ".join([*outcome.errors, *outcome.failures])
    if outcome.status == 422:
        if "쓸 수 없는 재료" in blob:
            return "없는 기능 지어냄"
        if "field" in blob.lower() or "필드" in blob:
            return "필드 오참조"
        if "재료가 하나도 없" in blob:
            return "모호한 요청 처리"
        return "스키마 위반"
    if any("기록 재사용 실패" in f or "새 기록을 만듦" in f for f in outcome.failures):
        return "기록 재사용 실패"
    if any("지어낸" in f or "unsupported" in f or "없는 기능" in f for f in outcome.failures):
        return "없는 기능 지어냄/놓침"
    return "기대 재료·설정 불일치"


# --- 앱·냉장고 준비 -----------------------------------------------------------


def prepare_env(daily_limit_krw: int) -> Path:
    """앱을 import하기 전에 임시 DB와 한도를 환경변수로 정한다."""
    tmp = Path(tempfile.mkdtemp(prefix="eval_compose_"))
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp / 'eval.db'}"
    os.environ["DAILY_LLM_LIMIT_KRW"] = str(daily_limit_krw)
    os.environ["INVITE_CODE"] = ""
    os.environ["ENV"] = "development"
    return tmp


def build_client() -> Any:
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import models  # noqa: F401
    from app.blocks import load_blocks
    from app.db import Base, get_db
    from app.editor import scheduling
    from app.main import create_app

    engine = create_engine(os.environ["DATABASE_URL"], connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    load_blocks()  # lifespan을 쓰지 않으므로 블록 등록을 직접 한다.
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Any:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    # 예약 실행 등록은 평가와 무관하다(propose는 저장하지 않는다).
    scheduling._engine_reschedule = lambda: None  # type: ignore[assignment]
    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)  # with 없이 쓰면 lifespan(스케줄러)은 시작하지 않는다.
    client.factory = factory  # type: ignore[attr-defined]
    return client


def prepare_user(client: Any) -> tuple[dict[str, str], int]:
    response = client.post("/auth/device")
    assert response.status_code == 201, response.text
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    # 식단 기록: 그 기록을 가진 반찬을 하나 만든다.
    made = client.post(
        "/agents",
        json={"config": {"name": "식단 기록", "collections": [DIET]}},
        headers=headers,
    )
    assert made.status_code == 201, made.text
    # todo 레시피 반찬: 할 일 기록(tasks)과 알림이 함께 생긴다.
    todo = client.post("/agents", json={"template_key": "todo"}, headers=headers)
    assert todo.status_code == 201, todo.text
    from sqlalchemy import select

    from app.models import User

    with client.factory() as db:
        user_id = db.scalars(select(User.id)).first()
    return headers, int(user_id)


class CostLimitReached(Exception):
    """누적 비용이 --max-cost-krw를 넘어 다음 LLM 호출을 막았다."""


class Recorder:
    """call_llm을 감싸 재시도 때 보낸 오류 메시지를 남기고, 호출 직전마다 비용 한도를 확인한다."""

    def __init__(self, spent_krw: Any = None, max_cost_krw: int | None = None) -> None:
        self.retry_errors: list[str] = []
        self.spent_krw = spent_krw  # () -> 지금까지 쓴 비용(원)
        self.max_cost_krw = max_cost_krw

    async def __call__(
        self, ctx: Any, block: str, messages: Any, tier: Any, schema: Any = None
    ) -> Any:
        from app import llm

        if self.spent_krw is not None and self.max_cost_krw is not None:
            spent = self.spent_krw()
            if spent > self.max_cost_krw:
                raise CostLimitReached(f"누적 비용 {spent}원 > 한도 {self.max_cost_krw}원")
        if len(messages) > 2:  # [system, user, assistant(직전 응답), user(오류)]
            self.retry_errors.append(messages[-1]["content"].split("오류:", 1)[-1].strip()[:600])
        return await llm.call_llm(ctx, block, messages, tier, schema)


def usage_totals(client: Any, user_id: int, after_id: int) -> tuple[int, ...]:
    """(호출 수, 비용, 입력, 출력, 캐시 쓰기, 캐시 읽기) — after_id 뒤의 LLMUsage 합계."""
    from sqlalchemy import func, select

    from app.models import LLMUsage

    columns = (
        LLMUsage.cost_krw,
        LLMUsage.input_tokens,
        LLMUsage.output_tokens,
        LLMUsage.cache_creation_input_tokens,
        LLMUsage.cache_read_input_tokens,
    )
    with client.factory() as db:
        row = db.execute(
            select(
                func.count(LLMUsage.id), *(func.coalesce(func.sum(c), 0) for c in columns)
            ).where(LLMUsage.user_id == user_id, LLMUsage.id > after_id)
        ).one()
    return tuple(int(value) for value in row)


def last_usage_id(client: Any, user_id: int) -> int:
    from sqlalchemy import func, select

    from app.models import LLMUsage

    with client.factory() as db:
        return int(
            db.scalar(
                select(func.coalesce(func.max(LLMUsage.id), 0)).where(LLMUsage.user_id == user_id)
            )
            or 0
        )


def run_case(
    client: Any, headers: dict[str, str], user_id: int, recorder: Recorder, index: int, case: Case
) -> Outcome:
    outcome = Outcome(index=index, message=case.message, why=case.why)
    before = last_usage_id(client, user_id)
    recorder.retry_errors.clear()
    started = time.monotonic()
    try:
        response = client.post(
            "/agents/compose/propose", json={"message": case.message}, headers=headers
        )
    except CostLimitReached as exc:
        outcome.seconds = time.monotonic() - started
        calls, outcome.cost_krw, outcome.input_tokens, outcome.output_tokens, *cache = usage_totals(
            client, user_id, before
        )
        outcome.cache_creation_tokens, outcome.cache_read_tokens = cache
        outcome.attempts = calls
        raise CostLimitReached(str(exc)) from exc
    outcome.seconds = time.monotonic() - started
    outcome.status = response.status_code
    (
        calls,
        outcome.cost_krw,
        outcome.input_tokens,
        outcome.output_tokens,
        outcome.cache_creation_tokens,
        outcome.cache_read_tokens,
    ) = usage_totals(client, user_id, before)
    outcome.attempts = calls
    outcome.retries = max(0, calls - 1)
    outcome.errors = list(recorder.retry_errors)
    body = response.json()
    if response.status_code == 200:
        outcome.proposal = body
        read_proposal(outcome, body)
    elif response.status_code == 422:
        detail = body.get("detail")
        errors = detail.get("errors", []) if isinstance(detail, dict) else []
        outcome.errors.extend(str(e)[:300] for e in errors)
        outcome.attempts = max(outcome.attempts, 2)
        outcome.retries = outcome.attempts - 1
    else:
        outcome.errors.append(f"{response.status_code}: {str(body)[:300]}")
    outcome.failures = check(outcome, case.expect)
    return outcome


# --- 결과 저장 ----------------------------------------------------------------


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render_markdown(
    outcomes: list[Outcome], label: str, model: str, started: datetime, note: str = ""
) -> str:
    total = len(outcomes)
    matched = sum(o.ok for o in outcomes)
    succeeded = sum(o.status == 200 for o in outcomes)
    cost = sum(o.cost_krw for o in outcomes)
    input_total = sum(o.input_tokens for o in outcomes)
    written = sum(o.cache_creation_tokens for o in outcomes)
    read = sum(o.cache_read_tokens for o in outcomes)
    n1 = [o for o in outcomes if CASES[o.index - 1].why.startswith("[N1]")]
    lines = [
        f"# 말로 반찬 만들기 평가{f' ({label})' if label else ''}",
        "",
        f"- 실행: {started.strftime('%Y-%m-%d %H:%M')} (Asia/Seoul)",
        f"- 모델(compose): {model}",
        *([f"- 중단: {note}"] if note else []),
        f"- 응답 성공(200): {succeeded}/{total}, 422: {sum(o.status == 422 for o in outcomes)}",
        f"- **기대 일치: {matched}/{total} ({matched / total:.0%})**",
        f"- 재시도가 있었던 요청: {sum(o.retries > 0 for o in outcomes)}, "
        f"LLM 호출 {sum(o.attempts for o in outcomes)}회",
        f"- 총 비용: {cost}원 (토큰 입력 {sum(o.input_tokens for o in outcomes):,} / "
        f"출력 {sum(o.output_tokens for o in outcomes):,}), "
        f"평균 {sum(o.seconds for o in outcomes) / total:.1f}초",
        f"- 요청당 평균: 비용 {cost / total:.1f}원, 입력 {input_total / total:,.0f} / "
        f"출력 {sum(o.output_tokens for o in outcomes) / total:,.0f} 토큰",
        f"- 프롬프트 캐시: 쓰기 {written:,} / 읽기 {read:,} 토큰 "
        f"(입력 중 캐시 읽기 {read / input_total if input_total else 0:.0%})",
        *([f"- N1 요청 기대 일치: {sum(o.ok for o in n1)}/{len(n1)}"] if n1 else []),
        "",
        "## 요약표",
        "",
        "| # | 요청 | 결과 | 카드 요약 | 기대와 일치 | 비용 |",
        "|---|---|---|---|---|---|",
    ]
    for o in outcomes:
        result = f"{o.status}" + (f" (재시도 {o.retries})" if o.retries else "")
        if o.status == 200:
            parts = [f"재료 {', '.join(o.blocks) or '없음'}"]
            if o.reused:
                parts.append(f"재사용 {', '.join(o.reused)}")
            if o.new:
                parts.append(f"새 기록 {', '.join(o.new)}")
            if o.unsupported:
                parts.append(f"unsupported {len(o.unsupported)}")
            result += " · " + " / ".join(parts)
        summary = " ; ".join(o.summaries) or "-"
        match = "✅" if o.ok else "❌ " + "; ".join(o.failures)
        lines.append(
            f"| {o.index} | {cell(o.message)} | {cell(result)} | {cell(summary)} "
            f"| {cell(match)} | {o.cost_krw}원 · {o.seconds:.0f}초 |"
        )
    lines += ["", "## 실패 상세", ""]
    failed = [o for o in outcomes if not o.ok]
    if not failed:
        lines.append("없음")
    for o in failed:
        lines += [
            f"### {o.index}. {o.message}",
            f"- 분류(자동 추정): {classify(o)}",
            f"- 기대: {next(c.why for c in CASES if c.message == o.message)}",
            f"- 불일치: {'; '.join(o.failures)}",
        ]
        if o.unsupported:
            lines.append(f"- unsupported: {' / '.join(o.unsupported)}")
        for error in o.errors:
            lines.append(f"- 재시도·오류: {error}")
        lines.append("")
    lines += ["## 전체 unsupported", ""]
    for o in outcomes:
        for item in o.unsupported:
            lines.append(f"- {o.index}. {item}")
    lines += ["", "## 요청별 카드 요약 전체", ""]
    for o in outcomes:
        mark = "✅" if o.ok else "❌"
        lines += [
            f"### {o.index}. {o.message} {mark}",
            f"- 결과 {o.status}, 재시도 {o.retries}, {o.cost_krw}원 "
            f"(입력 {o.input_tokens:,} 중 캐시 쓰기 {o.cache_creation_tokens:,}·"
            f"읽기 {o.cache_read_tokens:,}, 출력 {o.output_tokens:,})",
        ]
        if o.reused:
            lines.append(f"- 재사용: {', '.join(o.reused)}")
        if o.new:
            lines.append(f"- 새 기록: {', '.join(o.new)}")
        lines += [
            f"- 카드: {line}" if not line.startswith(" ") else f"  - {line.strip()}"
            for line in o.cards
        ] or ["- 카드: 없음"]
        for item in o.unsupported:
            lines.append(f"- unsupported: {item}")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="말로 반찬 만들기 품질 평가(실제 LLM 호출).")
    parser.add_argument("--label", default="", help="결과 파일 이름 뒤에 붙일 표식(before/after)")
    parser.add_argument("--only", nargs="+", type=int, help="실행할 요청 번호(1부터)")
    parser.add_argument(
        "--max-cost-krw", type=int, default=3000, help="누적 비용 한도(원), 넘으면 중단"
    )
    parser.add_argument(
        "--compose-model",
        default="",
        help="이번 실행에서만 쓸 말로 반찬 만들기 모델(LLM_MODEL_COMPOSE), 예: claude-sonnet-5-5",
    )
    parser.add_argument("--out-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument(
        "--rescore",
        nargs="+",
        type=Path,
        help="LLM 호출 없이 저장된 결과 JSON을 지금 기대로 다시 채점",
    )
    args = parser.parse_args()

    if args.rescore:
        rescored = rescore(args.rescore)
        for o in rescored:
            mark = "OK" if o.ok else "NG " + "; ".join(o.failures)
            print(f"[{o.index:2}] {mark}  {o.message}")
        print(f"\n기대 일치 {sum(o.ok for o in rescored)}/{len(rescored)} (다시 채점)")
        return 0

    if args.only and (bad := [i for i in args.only if not 1 <= i <= len(CASES)]):
        parser.error(f"--only 번호는 1~{len(CASES)}입니다: {bad}")
    if args.compose_model:
        os.environ["LLM_MODEL_COMPOSE"] = args.compose_model
    # 평가용 한도: 앱의 하루 한도(.env)가 평가를 막지 않게 한다. 실제 상한은 --max-cost-krw.
    tmp = prepare_env(daily_limit_krw=max(args.max_cost_krw * 10, 10000))
    client = build_client()

    from app import llm
    from app.llm.settings import get_llm_settings
    from app.routers.agent_edit import get_llm_fn

    settings = get_llm_settings()
    if settings.api_key() is None:
        print(
            "LLM 키가 없습니다. backend/.env 또는 환경변수에 API 키를 넣어 주세요.", file=sys.stderr
        )
        return 2
    model = settings.model_for("smart", block="composer")
    headers, user_id = prepare_user(client)
    recorder = Recorder(
        spent_krw=lambda: usage_totals(client, user_id, 0)[1], max_cost_krw=args.max_cost_krw
    )
    client.app.dependency_overrides[get_llm_fn] = lambda: recorder

    selected = [(i, c) for i, c in enumerate(CASES, 1) if not args.only or i in args.only]
    started = datetime.now(ZoneInfo("Asia/Seoul"))
    outcomes: list[Outcome] = []
    total_cost = 0
    exit_code = 0
    note = ""
    for index, case in selected:
        try:
            outcome = run_case(client, headers, user_id, recorder, index, case)
        except llm.LLMUnavailable as exc:  # 방어: 라우터가 503으로 바꾸지만 직접 예외도 막는다.
            print(f"LLM 사용 불가: {exc}", file=sys.stderr)
            return 2
        except CostLimitReached as exc:
            note = f"{index}번 요청 중 {exc}"
            print(f"비용 한도로 중단: {note}", file=sys.stderr)
            exit_code = 3
            break
        outcomes.append(outcome)
        total_cost += outcome.cost_krw
        mark = "OK " if outcome.ok else "NG "
        print(
            f"[{index:2}/{len(CASES)}] {mark}{outcome.status} 재시도{outcome.retries} "
            f"{outcome.cost_krw}원 {outcome.seconds:.0f}초  {case.message}"
        )
        if outcome.status == 503:
            print(f"  503: {outcome.errors}", file=sys.stderr)
            exit_code = 2
            break
        if total_cost > args.max_cost_krw:
            note = f"누적 비용 {total_cost}원이 한도 {args.max_cost_krw}원을 넘음({index}번 뒤)"
            print(f"비용 한도로 중단: {note}", file=sys.stderr)
            exit_code = 3
            break

    if outcomes:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        stem = started.strftime("%Y-%m-%d") + (f"-{args.label}" if args.label else "")
        md_path = args.out_dir / f"{stem}.md"
        md_path.write_text(
            render_markdown(outcomes, args.label, model, started, note), encoding="utf-8"
        )
        raw = [
            {
                "index": o.index,
                "message": o.message,
                "status": o.status,
                "failures": o.failures,
                "errors": o.errors,
                "proposal": o.proposal,
            }
            for o in outcomes
        ]
        (args.out_dir / f"{stem}.json").write_text(
            json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        matched = sum(o.ok for o in outcomes)
        spent = usage_totals(client, user_id, 0)[1]
        print(f"\n기대 일치 {matched}/{len(outcomes)}, 총 비용 {spent}원 → {md_path}")
    print(f"(임시 DB: {tmp})")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
