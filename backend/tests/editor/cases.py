"""한국어 편집 요청 픽스처. LLM 응답(JSON Patch)은 가짜이고, 기대값은 코드가 만든 diff 요약이다.

템플릿 인덱스
- ledger: steps 0 sms_parse, 1 csv_parse, 2 receipt_extract, 3 categorize, 4 save_transactions
          outputs 0 weekly_report(일 21시), 1 budget_alert(월 500,000원, 80%·100%)
- class_alarm: triggers 0 data_changed(courses), 1 data_changed(assignments),
                        2 schedule(매일 0시 5분)
               steps 0 schedule_plan(7일, 과제 24·1시간 전)
"""

from dataclasses import dataclass, field
from typing import Any

from app.editor.schemas import LLMEditResponse
from tests.editor.helpers import llm_response, op


@dataclass(frozen=True)
class EditCase:
    id: str
    template: str
    message: str
    response: LLMEditResponse
    summary: list[str]
    unsupported: list[str] = field(default_factory=list)
    # (new_config 안의 JSON Pointer, 기대값)
    checks: list[tuple[str, Any]] = field(default_factory=list)


EMAIL = "이메일 발송(이메일을 보내는 블록이 없음)"
KAKAO = "카카오톡 알림(카카오톡으로 보내는 블록이 없음)"
EXPORT = "엑셀 내보내기(파일을 만드는 블록이 없음)"

CASES: list[EditCase] = [
    EditCase(
        id="cafe_limit",
        template="ledger",
        message="카페 한도 3만원으로",
        response=llm_response(
            op("add", "/outputs/1/config/category_budgets", {"카페": 30000}),
        ),
        summary=["예산 알림 · 카테고리별 월 한도 · 카페: 없음 → 30,000원"],
        checks=[("/outputs/1/config/category_budgets/카페", 30000)],
    ),
    EditCase(
        id="report_daily",
        template="ledger",
        message="리포트 매일 받을래",
        response=llm_response(op("replace", "/outputs/0/trigger/cron", "0 21 * * *")),
        summary=["주간 리포트: 일요일 21시 → 매일 21시"],
        checks=[("/outputs/0/trigger/cron", "0 21 * * *")],
    ),
    EditCase(
        id="assignment_drop_day_before",
        template="class_alarm",
        message="과제 알림 하루 전은 빼줘",
        response=llm_response(
            op("remove", "/steps/0/config/assignment_remind_before_hours/0"),
        ),
        summary=["수업 알림 계획 · 과제 마감 알림: 24시간 전, 1시간 전 → 1시간 전"],
        checks=[("/steps/0/config/assignment_remind_before_hours", [1])],
    ),
    EditCase(
        id="class_two_hours",
        template="class_alarm",
        message="수업 알림 2시간 전으로",
        response=llm_response(op("add", "/steps/0/config/class_remind_before_minutes", 120)),
        summary=["수업 알림 계획 · 수업 시작 전 알림: 10분 전 → 120분 전"],
        checks=[("/steps/0/config/class_remind_before_minutes", 120)],
    ),
    EditCase(
        id="report_polite",
        template="ledger",
        message="리포트 말투 존댓말로",
        response=llm_response(op("add", "/outputs/0/config/tone", "존댓말")),
        summary=["주간 리포트 · 말투: 반말 → 존댓말"],
        checks=[("/outputs/0/config/tone", "존댓말")],
    ),
    EditCase(
        id="email_unsupported",
        template="ledger",
        message="이메일로도 보내줘",
        response=llm_response(unsupported=(EMAIL,)),
        summary=[],
        unsupported=[EMAIL],
    ),
    EditCase(
        id="budget_400k",
        template="ledger",
        message="예산 40만원으로 줄여줘",
        response=llm_response(op("replace", "/outputs/1/config/monthly_budget", 400000)),
        summary=["예산 알림 · 월 예산: 500,000원 → 400,000원"],
        checks=[("/outputs/1/config/monthly_budget", 400000)],
    ),
    EditCase(
        id="budget_threshold_90",
        template="ledger",
        message="예산 90% 넘을 때도 알려줘",
        response=llm_response(
            op("replace", "/outputs/1/config/thresholds_percent", [80, 90, 100]),
        ),
        summary=["예산 알림 · 알림 기준: 80%, 100% → 80%, 90%, 100%"],
    ),
    EditCase(
        id="report_monday_morning",
        template="ledger",
        message="주간 리포트 월요일 아침 9시로 옮겨줘",
        response=llm_response(op("replace", "/outputs/0/trigger/cron", "0 9 * * mon")),
        summary=["주간 리포트: 일요일 21시 → 월요일 9시"],
    ),
    EditCase(
        id="report_weekday_evening",
        template="ledger",
        message="리포트는 평일 저녁 6시 반에 줘",
        response=llm_response(op("replace", "/outputs/0/trigger/cron", "30 18 * * mon-fri")),
        summary=["주간 리포트: 일요일 21시 → 평일 18시 30분"],
    ),
    EditCase(
        id="add_monthly_report",
        template="ledger",
        message="월간 리포트도 매달 1일 아침에 받고 싶어",
        response=llm_response(
            op(
                "add",
                "/outputs/-",
                {
                    "block": "monthly_report",
                    "config": {},
                    "trigger": {"type": "schedule", "cron": "0 9 1 * *", "timezone": "Asia/Seoul"},
                },
            ),
        ),
        summary=["추가: 월간 리포트 (매월 1일 9시)"],
        checks=[("/outputs/2/block", "monthly_report")],
    ),
    EditCase(
        id="drop_receipt",
        template="ledger",
        message="영수증 기능은 이제 안 쓸래",
        response=llm_response(
            op("remove", "/steps/2"),
            op("replace", "/triggers/0/accepts", ["sms_text", "statement_file"]),
        ),
        summary=[
            "직접 입력 · 받는 입력 종류: "
            "결제 문자, 카드 명세서, 영수증 사진 → 결제 문자, 카드 명세서",
            "삭제: 영수증 인식",
        ],
        checks=[("/steps/2/block", "categorize")],
    ),
    EditCase(
        id="categorize_without_ai",
        template="ledger",
        message="분류할 때 AI는 쓰지 마",
        response=llm_response(op("replace", "/steps/3/config/use_llm", False)),
        summary=["카테고리 분류 · AI 분류 사용: 켜짐 → 꺼짐"],
    ),
    EditCase(
        id="plan_two_weeks",
        template="class_alarm",
        message="수업 알림 2주치 미리 만들어줘",
        response=llm_response(op("replace", "/steps/0/config/days_ahead", 14)),
        summary=["수업 알림 계획 · 미리 계획할 기간: 7일 → 14일"],
    ),
    EditCase(
        id="plan_refresh_morning",
        template="class_alarm",
        message="알림 계획은 아침 7시에 새로 짜줘",
        response=llm_response(op("replace", "/triggers/2/cron", "0 7 * * *")),
        summary=["예약 실행: 매일 0시 5분 → 매일 7시"],
    ),
    EditCase(
        id="top_merchants_five",
        template="ledger",
        message="주간 리포트에 가맹점 5개까지 보여줘",
        response=llm_response(op("add", "/outputs/0/config/top_merchants", 5)),
        summary=["주간 리포트 · 상위 가맹점 수: 3개 → 5개"],
    ),
    EditCase(
        id="rename_agent",
        template="ledger",
        message="에이전트 이름을 내 가계부로 바꿔줘",
        response=llm_response(op("replace", "/name", "내 가계부")),
        summary=["이름: 가계부 → 내 가계부"],
    ),
    EditCase(
        id="budget_and_kakao",
        template="ledger",
        message="예산 40만원으로 하고 카톡으로도 알려줘",
        response=llm_response(
            op("replace", "/outputs/1/config/monthly_budget", 400000),
            unsupported=(KAKAO,),
        ),
        summary=["예산 알림 · 월 예산: 500,000원 → 400,000원"],
        unsupported=[KAKAO],
    ),
    EditCase(
        id="export_unsupported",
        template="ledger",
        message="결제 문자 오면 바로 엑셀로 내보내줘",
        response=llm_response(unsupported=(EXPORT,)),
        summary=[],
        unsupported=[EXPORT],
    ),
    EditCase(
        id="stop_assignment_trigger",
        template="class_alarm",
        message="과제가 바뀔 때는 다시 계획 안 짜도 돼",
        response=llm_response(op("remove", "/triggers/1")),
        summary=["트리거 삭제: 과제 변경 시 실행"],
    ),
]
