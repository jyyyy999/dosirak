"""조립 화면용 재료 설명. 등록한 재료마다 항목을 명시한다."""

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
