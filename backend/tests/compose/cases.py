"""한국어 요청 픽스처. 가짜 LLM 응답(설정)과 기대하는 미리보기를 함께 둔다."""

import json
from dataclasses import dataclass, field
from typing import Any

from app.compose.schemas import LLMComposeResponse
from tests.compose.conftest import DIET


def llm(
    name: str,
    config: dict[str, Any],
    *,
    reused: tuple[str, ...] = (),
    unsupported: tuple[str, ...] = (),
    lunchbox_id: int | None = None,
    new_lunchbox_name: str | None = "생활",
) -> LLMComposeResponse:
    return LLMComposeResponse(
        name=name,
        lunchbox_id=lunchbox_id,
        new_lunchbox_name=None if lunchbox_id is not None else new_lunchbox_name,
        config_json=json.dumps({"name": name, **config}, ensure_ascii=False),
        reused_collections=list(reused),
        unsupported=list(unsupported),
    )


@dataclass
class Case:
    message: str
    response: LLMComposeResponse
    blocks: list[str]
    summaries: list[str]
    reused: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)


DAILY = {"type": "schedule", "cron": "5 0 * * *", "timezone": "Asia/Seoul"}

WATER = {
    "key": "water",
    "name": "물 마시기",
    "fields": [
        {"key": "at", "label": "시각", "type": "datetime"},
        {"key": "cups", "label": "잔 수", "type": "integer", "required": True},
    ],
    "display": {
        "primary_field": "cups",
        "summaries": [{"field": "cups", "agg": "sum", "period": "day", "label": "오늘"}],
    },
}

CASES: list[Case] = [
    Case(
        "아침 8시 저녁 9시에 약 먹으라고 알려줘",
        llm(
            "약 알림",
            {
                "triggers": [DAILY],
                "steps": [
                    {
                        "block": "recurring_reminder",
                        "config": {
                            "schedules": [
                                {"time": "08:00", "title": "약 먹을 시간"},
                                {"time": "21:00", "title": "약 먹을 시간"},
                            ]
                        },
                    }
                ],
            },
        ),
        ["recurring_reminder"],
        ["매일 08:00, 21:00에 약 먹을 시간"],
    ),
    Case(
        "식단에서 약이랑 영양제만 시간 되면 알려줘",
        llm(
            "약·영양제 알림",
            {
                "triggers": [DAILY],
                "steps": [
                    {
                        "block": "record_reminder",
                        "config": {
                            "collection": "diet",
                            "when_field": "at",
                            "until_field": "done",
                            "title_template": "{name} 먹을 시간",
                            "where": {
                                "rules": [
                                    {"field": "kind", "op": "=", "value": "약"},
                                    {"field": "kind", "op": "=", "value": "영양제"},
                                ],
                                "match": "any",
                            },
                        },
                    }
                ],
            },
            reused=("diet",),
        ),
        ["record_reminder"],
        [
            "식단 · 종류가 약 또는 종류가 영양제 조건이면 · 시각이 되면 알림 · "
            "먹음 체크 전까지 30·60·180분 뒤, 다음 날부터 매일 08:00 재알림"
        ],
        reused=["diet"],
    ),
    Case(
        "매일 물 마신 거 기록하고 밤 9시에 몇 잔인지 알려줘",
        llm(
            "물 마시기",
            {
                "triggers": [{"type": "manual_input", "accepts": ["text"]}],
                "steps": [
                    {"block": "text_input", "config": {}},
                    {"block": "llm_extract", "config": {"collection": "water"}},
                    {"block": "save_records", "config": {}},
                ],
                "outputs": [
                    {
                        "block": "digest_report",
                        "config": {"collection": "water", "period": "day", "title": "오늘 물"},
                        "trigger": {"type": "schedule", "cron": "0 21 * * *"},
                    }
                ],
                "collections": [WATER],
            },
        ),
        ["text_input", "llm_extract", "save_records", "digest_report"],
        [
            "말로 기록하기 → 물 마시기(시각, 잔 수)",
            "물 마시기 일간 요약 · 잔 수 합계 · 매일 21:00",
        ],
        new=["water"],
    ),
    Case(
        "알바 출근 30분 전에 알려줘",
        llm(
            "출근 알림",
            {
                "triggers": [DAILY],
                "steps": [
                    {
                        "block": "record_reminder",
                        "config": {
                            "collection": "shifts",
                            "when_field": "start",
                            "until_field": "checked",
                            "title_template": "30분 뒤 출근",
                            "before": [30],
                        },
                    }
                ],
            },
            reused=("shifts",),
        ),
        ["record_reminder"],
        [
            "알바 근무 · 30분 전과 출근이 되면 알림 · "
            "출근 확인 체크 전까지 30·60·180분 뒤, 다음 날부터 매일 08:00 재알림"
        ],
        reused=["shifts"],
    ),
    Case(
        "매주 월요일 아침에 지난주 운동 요약해줘",
        llm(
            "주간 운동 요약",
            {
                "outputs": [
                    {
                        "block": "digest_report",
                        "config": {
                            "collection": "workout",
                            "period": "week",
                            "title": "지난주 운동 요약",
                        },
                        "trigger": {"type": "schedule", "cron": "0 8 * * mon"},
                    }
                ]
            },
            reused=("workout",),
        ),
        ["digest_report"],
        ["운동 주간 요약 · 기록 수 · 월요일 08:00"],
        reused=["workout"],
    ),
    Case(
        "할 일 안 끝나면 계속 알려줘",
        llm(
            "할 일 계속 알림",
            {
                "triggers": [DAILY],
                "steps": [
                    {
                        "block": "record_reminder",
                        "config": {
                            "collection": "tasks",
                            "when_field": "due",
                            "until_field": "done",
                            "title_template": "{title} 아직 안 끝났어요",
                            "escalation": [30, 60],
                            "actions": [{"id": "done", "label": "끝냈어요"}],
                        },
                    }
                ],
            },
        ),
        ["record_reminder"],
        ["할 일 · 마감이 되면 알림 · 완료 체크 전까지 30분 뒤, 60분마다 재알림"],
        reused=["tasks"],
    ),
    Case(
        "이메일로 보내줘",
        llm("이메일", {}, unsupported=("이메일 발송(이메일을 보내는 재료가 없음)",)),
        [],
        [],
        unsupported=["이메일 발송(이메일을 보내는 재료가 없음)"],
    ),
    Case(
        "알바 있는 날은 운동 알림 저녁으로",
        llm(
            "운동 알림",
            {
                "triggers": [DAILY],
                "steps": [
                    {
                        "block": "record_reminder",
                        "config": {
                            "collection": "workout",
                            "when_field": "planned_at",
                            "until_field": "done",
                            "title_template": "{exercise} 할 시간",
                            "shift_if": [
                                {
                                    "when": {
                                        "rules": [{"op": "exists_in", "collection": "shifts"}]
                                    },
                                    "to": "20:00",
                                }
                            ],
                        },
                    }
                ],
            },
            reused=("workout",),
        ),
        ["record_reminder"],
        [
            "운동 · 예정이 되면 알림 · 같은 날 알바 근무 기록이 있으면 20:00에 알림 · "
            "완료 체크 전까지 30·60·180분 뒤, 다음 날부터 매일 08:00 재알림"
        ],
        reused=["shifts", "workout"],
    ),
    Case(
        "평일 아침 7시에 영양제 먹으라고 알려주고 버튼 누르면 식단에 기록해줘",
        llm(
            "영양제 알림",
            {
                "triggers": [DAILY],
                "steps": [
                    {
                        "block": "recurring_reminder",
                        "config": {
                            "schedules": [
                                {
                                    "time": "07:00",
                                    "weekdays": ["mon", "tue", "wed", "thu", "fri"],
                                    "title": "영양제 챙기기",
                                    "actions": [
                                        {
                                            "id": "taken",
                                            "label": "먹었어요",
                                            "record": {
                                                "collection": "diet",
                                                "data": {
                                                    "name": "영양제",
                                                    "kind": "영양제",
                                                    "done": True,
                                                },
                                            },
                                        }
                                    ],
                                }
                            ]
                        },
                    }
                ],
            },
        ),
        ["recurring_reminder"],
        ["평일 07:00에 영양제 챙기기"],
        reused=["diet"],
    ),
    Case(
        "운동 기록 중에 30분 넘은 것만 모아서 주말에 알려줘",
        llm(
            "긴 운동 모아보기",
            {
                "outputs": [
                    {
                        "block": "digest_report",
                        "config": {"collection": "workout", "period": "week"},
                        "trigger": {"type": "schedule", "cron": "0 20 * * sun"},
                    }
                ]
            },
            unsupported=("30분 넘은 운동만 골라 보고하기(보고 재료에 조건을 걸 수 없음)",),
        ),
        ["digest_report"],
        ["운동 주간 요약 · 기록 수 · 일요일 20:00"],
        reused=["workout"],
        unsupported=["30분 넘은 운동만 골라 보고하기(보고 재료에 조건을 걸 수 없음)"],
    ),
    Case(
        "매일 밤 10시에 내일 할 일 정리하라고 알려줘",
        llm(
            "할 일 정리 알림",
            {
                "triggers": [DAILY],
                "steps": [
                    {
                        "block": "recurring_reminder",
                        "config": {
                            "schedules": [
                                {
                                    "time": "22:00",
                                    "title": "내일 할 일 정리",
                                    "deeplink": "dosirak://collections",
                                }
                            ]
                        },
                    }
                ],
            },
        ),
        ["recurring_reminder"],
        ["매일 22:00에 내일 할 일 정리"],
    ),
]

assert len(CASES) >= 10
assert DIET["key"] == "diet"
