"""조립 화면용 재료 설명. 등록한 재료마다 항목을 명시한다."""

from typing import Any

from app.engine.block import BLOCK_REGISTRY

# 이름, 설명, Tabler 아이콘, 분류
CATALOG = {
    "active_period": (
        "기간 한정",
        "시작일부터 종료일까지만 반찬을 실행합니다. 매년 같은 기간도 정할 수 있어요.",
        "calendar",
        "조건",
    ),
    "threshold_alert": (
        "합계 기준 알림",
        "하루·주·월 기록의 숫자 합계나 횟수가 기준 초과·미만이면 기간마다 한 번 알립니다. "
        "특정 요일 점검은 예약 출력으로 정해요.",
        "bell",
        "출력",
    ),
    "echo": ("입력 확인", "입력한 문구를 그대로 돌려줍니다.", "message", "출력"),
    "condition": (
        "조건",
        "조건에 맞는 기록만 다음 단계로 보냅니다. 다른 냉장고에 같은 날 기록이 있는지도 볼 수 "
        "있어요.",
        "filter",
        "조건",
    ),
    "device_export": (
        "기기 내보내기",
        "기록을 기기의 일정이나 미리알림과 연결합니다.",
        "device-mobile",
        "출력",
    ),
    "schedule_plan": (
        "시간표 알림",
        "수업과 과제 일정을 확인해 알림을 준비합니다.",
        "calendar",
        "언제",
    ),
    "save_assignments": ("과제 저장", "추출한 과제를 저장합니다.", "checklist", "기록"),
    "recurring_reminder": ("반복 알림", "정해 둔 주기로 알립니다.", "repeat", "언제"),
    "record_reminder": (
        "계속 알림",
        "기록의 날짜와 완료 여부에 맞춰 알립니다. "
        "생일·기념일은 매년 같은 월·일에 사전 알림도 가능해요. "
        "조건이 맞으면 알림 시각을 옮길 수 있어요.",
        "bell",
        "언제",
    ),
    "voice_input": ("음성 입력", "녹음한 음성을 글로 옮깁니다.", "microphone", "기록"),
    "summary_record": ("요약 저장", "요약한 내용을 기록으로 저장합니다.", "notes", "기록"),
    "chunk_text": ("글 나누기", "긴 글을 처리할 수 있는 길이로 나눕니다.", "cut", "동작"),
    "weekly_report": ("주간 지출 보고", "이번 주 지출을 정리합니다.", "calendar-week", "출력"),
    "monthly_report": ("월간 지출 보고", "이번 달 지출을 정리합니다.", "calendar-month", "출력"),
    "budget_alert": ("예산 알림", "지출이 예산 기준에 도달하면 알립니다.", "wallet", "출력"),
    "sms_parse": ("결제 문자 읽기", "결제 문자에서 거래 내역을 읽습니다.", "message", "기록"),
    "csv_parse": (
        "명세서 읽기",
        "명세서 파일에서 거래 내역을 읽습니다.",
        "file-spreadsheet",
        "기록",
    ),
    "save_transactions": ("거래 저장", "분류한 거래를 저장합니다.", "database", "기록"),
    "receipt_extract": ("영수증 읽기", "영수증 사진에서 거래 내역을 읽습니다.", "receipt", "기록"),
    "categorize": ("거래 분류", "거래를 지출 항목별로 분류합니다.", "tags", "동작"),
    "subscription_reminder": (
        "구독 결제 알림",
        "다가오는 구독 결제일을 알려줍니다.",
        "bell",
        "언제",
    ),
    "notion_export": ("노션 내보내기", "정리한 내용을 노션에 보냅니다.", "external-link", "출력"),
    "detect_subscriptions": ("구독 찾기", "반복되는 결제에서 구독을 찾습니다.", "search", "동작"),
    "text_input": ("글 입력", "입력한 글을 정리합니다.", "pencil", "기록"),
    "save_records": ("기록 저장", "확인한 내용을 냉장고에 저장합니다.", "database", "기록"),
    "llm_summarize": ("요약", "글이나 기간별 기록을 요약합니다.", "list", "동작"),
    "llm_extract": ("기록 추출", "입력에서 냉장고에 담을 값을 읽습니다.", "list-details", "동작"),
    "digest_report": (
        "기록 보고",
        "기간별 기록을 모아 알려줍니다. 목표까지 남은 양과 하루 권장량도 계산해요.",
        "report",
        "출력",
    ),
}


def field_refs(name: str) -> list[str]:
    refs = [
        key for key in BLOCK_REGISTRY[name].config_schema.model_fields if key.endswith("_field")
    ]
    return refs + {
        "condition": ["rules[].field", "rules[].date_field"],
        "record_reminder": [
            "where.rules[].field",
            "where.rules[].date_field",
            "shift_if[].when.rules[].field",
            "shift_if[].when.rules[].date_field",
        ],
        "save_records": ["dedup_fields[]"],
    }.get(name, [])


# ---------------------------------------------------------------------------
# 문장 틀. 반찬 설정을 "빈칸 채우기 문장"으로 보여줄 때 쓴다(app.friendly.sentence).
#   {"text": 문구} | {"slot": config 경로("a.b", 루트 자체는 ""), "kind": 빈칸 종류, ...}
#   kind: collection·field·values·time·times·weekdays·duration·number·text_template·text,
#         rules(조건 목록을 펼침)·schedules(반복 알림 규칙을 펼침)
#   labels: 선택지 이름(불리언은 "true"/"false"), empty: 값이 비었을 때 요약에 쓸 말,
#   when: 이 경로 값이 있을 때만 넣음. 경로 목록이면 모두 있을 때, {경로: 값}이면 값이 같을 때
# ---------------------------------------------------------------------------

type SentencePart = dict[str, Any]


def _t(text: str, **extra: Any) -> SentencePart:
    return {"text": text, **extra}


def _s(path: str, kind: str, **extra: Any) -> SentencePart:
    return {"slot": path, "kind": kind, **extra}


def _yes_no(yes: str, no: str) -> dict[str, str]:
    return {"true": yes, "false": no}


_PERIODS = {"day": "하루", "week": "한 주", "month": "한 달"}
_CONFIRM = _yes_no("확인을 받아요", "확인하지 않아요")

SENTENCES: dict[str, list[SentencePart]] = {
    "active_period": [
        _s("active_from", "text"),
        _t("부터 "),
        _s("active_until", "text"),
        _t("까지 "),
        _s("yearly", "values", labels=_yes_no("매년", "올해만")),
        _t(" 실행해요."),
    ],
    "threshold_alert": [
        _s("period", "values", labels=_PERIODS),
        _t(" 동안 "),
        _s("collection", "collection"),
        _t(" 기록의 "),
        _s("sum_field", "field", empty="기록 횟수"),
        _t(" 합계가 "),
        _s("threshold", "number"),
        _t(" "),
        _s(
            "comparison",
            "values",
            labels={"above": "초과하면", "below": "미만이면"},
            empty="기준에 닿으면",
        ),
        _t(" 한 번 알려줘요."),
    ],
    "echo": [
        _t("입력한 말을 "),
        _s("prefix", "text", when="prefix"),
        _t(" 뒤에 붙여 ", when="prefix"),
        _t("돌려줘요."),
    ],
    "condition": [_s("", "rules"), _t(" 기록만 다음 단계로 보내요.")],
    "device_export": [
        _s("collection", "collection"),
        _t(" 기록의 "),
        _s("title_field", "field"),
        _t("과 "),
        _s("start_field", "field"),
        _t("을 기기 "),
        _s("target", "values", labels={"calendar": "일정", "reminders": "미리 알림"}),
        _t("에 내보내요."),
    ],
    # 수업 알림 시점은 과목(Course.notify_before_min)마다 정해서 빈칸으로 두지 않는다.
    # 계획 기간(days_ahead)은 내부 값이라 문장에 넣지 않는다.
    "schedule_plan": [
        _t("수업 시작 전(과목마다 정한 시간)과 과제 마감 "),
        _s("assignment_remind_before_hours", "number"),
        _t(" 전에 알리고, "),
        _s("briefing_time", "time"),
        _t("에 오늘 브리핑을 "),
        _s("briefing_enabled", "values", labels=_yes_no("보내요", "보내지 않아요")),
        _t("(주말엔 ", when="briefing_enabled"),
        _s(
            "briefing_on_weekends",
            "values",
            labels=_yes_no("보내요", "쉬어요"),
            when="briefing_enabled",
        ),
        _t(")", when="briefing_enabled"),
        _t("."),
    ],
    "save_assignments": [
        _t("읽은 과제를 "),
        _s("collection", "collection"),
        _t("에 저장하고, 저장하기 전에 "),
        _s("confirm_before_save", "values", labels=_CONFIRM),
        _t("."),
    ],
    "recurring_reminder": [_s("schedules", "schedules"), _t(" 알려줘요.")],
    "record_reminder": [
        _s("collection", "collection"),
        _t(" 기록에서 "),
        _s("where", "rules"),
        _t(" 것을 "),
        _t("매년 ", when={"repeat": "yearly"}),
        _s("before", "duration", when="before"),
        _t(" 전과 ", when="before"),
        _s("when_field", "field"),
        _t(" 시각에 알려줘요.", when={"until_field": None}),
        _t(" 시각에 알려주고, ", when="until_field"),
        _s("until_field", "field", when="until_field"),
        _t(" 체크 전까지", when="until_field"),
        _t(" ", when=["until_field", "escalation"]),
        _s("escalation", "duration", when=["until_field", "escalation"]),
        _t("에 다시 알려줘요", when=["until_field", "escalation"]),
        _t(".", when="until_field"),
        _t(" "),
        _s("quiet_hours.start", "time"),
        _t("~"),
        _s("quiet_hours.end", "time"),
        _t("에는 알림을 미뤄요."),
    ],
    "voice_input": [_t("녹음을 최대 "), _s("max_minutes", "duration"), _t("까지 글로 옮겨요.")],
    "summary_record": [
        _t("요약한 내용을 "),
        _s("collection", "collection"),
        _t(" 기록의 "),
        _s("summary_field", "field"),
        _t(" 항목에 저장해요."),
    ],
    "chunk_text": [
        _t("긴 글을 "),
        _s("unit", "values", labels={"minutes": "녹음 시간", "chars": "글자 수"}),
        _t(" 기준으로 녹음 "),
        _s("minutes", "duration"),
        _t(" 또는 "),
        _s("chars", "number"),
        _t("씩 나눠요."),
    ],
    "weekly_report": [
        _t("이번 주 지출을 정리해 상위 가맹점 "),
        _s("top_merchants", "number"),
        _t("을 보여주고, 지난주와 "),
        _s("compare_prev_week", "values", labels=_yes_no("비교해요", "비교하지 않아요")),
        _t("."),
    ],
    "monthly_report": [
        _t("이번 달 지출을 정리해 상위 가맹점 "),
        _s("top_merchants", "number"),
        _t("을 "),
        _s("tone", "text"),
        _t("로 알려줘요."),
    ],
    "budget_alert": [
        _t("한 달 예산 "),
        _s("monthly_budget", "number", empty="(미정)"),
        _t("의 "),
        _s("thresholds_percent", "number"),
        _t("에 도달하면 알려줘요."),
    ],
    "sms_parse": [
        _t("결제 문자에서 거래를 읽어요."),
        _t(" ", when="ignore_keywords"),
        _s("ignore_keywords", "text", when="ignore_keywords"),
        _t("이 들어간 문자는 건너뛰어요.", when="ignore_keywords"),
        _t(" 결제수단을 못 읽으면 ", when="default_payment_method"),
        _s("default_payment_method", "text", when="default_payment_method"),
        _t("로 적어요.", when="default_payment_method"),
    ],
    "csv_parse": [
        _s("card_company", "text", empty="자동으로 찾은 카드사"),
        _t(" 명세서 파일에서 거래를 읽어요."),
    ],
    "save_transactions": [
        _t("분류한 거래를 저장하고, 저장하기 전에 "),
        _s("confirm_before_save", "values", labels=_CONFIRM),
        _t("."),
    ],
    "receipt_extract": [
        _t("영수증 사진에서 거래를 읽어요."),
        _t(" 결제수단을 못 읽으면 ", when="default_payment_method"),
        _s("default_payment_method", "text", when="default_payment_method"),
        _t("로 적어요.", when="default_payment_method"),
    ],
    "categorize": [
        _t("거래를 "),
        _s("categories", "text"),
        _t(" 중 하나로 나누고, 규칙으로 못 정하면 "),
        _s("use_llm", "values", labels=_yes_no("AI가 골라요", "기타로 둬요")),
        _t("."),
    ],
    "subscription_reminder": [
        _s("collection", "collection"),
        _t("의 다음 결제일 "),
        _s("days_before", "number"),
        _t(" 전 "),
        _s("time", "time"),
        _t("에 '"),
        _s("title", "text_template"),
        _t("'라고 알려줘요."),
    ],
    "notion_export": [
        _t("정리한 내용을 노션 "),
        _s("path_template", "text_template"),
        _t(" 페이지로 "),
        _s("enabled", "values", labels=_yes_no("보내요", "보내지 않아요")),
        _t("."),
    ],
    "detect_subscriptions": [
        _t("최근 "),
        _s("lookback_days", "number"),
        _t(" 동안 "),
        _s("min_occurrences", "number"),
        _t(" 이상 반복된 결제를 찾아 "),
        _s("collection", "collection"),
        _t("에 모아요."),
    ],
    "text_input": [_t("입력한 글을 최대 "), _s("max_chars", "number"), _t("까지 정리해요.")],
    "save_records": [
        _t("확인한 내용을 냉장고에 저장하고, 저장하기 전에 "),
        _s("confirm_before_save", "values", labels=_CONFIRM),
        _t("."),
    ],
    "llm_summarize": [
        _s("collection", "collection", when="collection"),
        _t(" 기록을 ", when="collection"),
        _s("period", "values", labels=_PERIODS, when="collection"),
        _t(" 단위로 ", when="collection"),
        _t("받은 글을 ", when={"collection": None}),
        _s("length", "text"),
        _t(" "),
        _s("tone", "text"),
        _t(" 요약해요."),
    ],
    "llm_extract": [_t("입력에서 "), _s("collection", "collection"), _t("에 담을 값을 읽어요.")],
    "digest_report": [
        _s("period", "values", labels=_PERIODS),
        _t(" 동안의 "),
        _s("collection", "collection"),
        _t(" 기록을 "),
        _s(
            "summary_type",
            "values",
            labels={"summary": "모아서", "goal_remaining": "목표까지 남은 양과 함께"},
        ),
        _t(" 알려줘요."),
    ],
}
