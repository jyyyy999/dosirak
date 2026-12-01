# 워커별 담당 경로

| 워커 | 담당 경로 | 내용 |
|---|---|---|
| W0 | 리포 전체 뼈대 (최초 1회) | 모델, 블록 인터페이스, 라우터 골격, 템플릿, 모바일 뼈대 |
| W1 | backend/app/engine/ | 실행 엔진, 트리거, 스케줄러, 푸시 발송 |
| W2 | backend/app/llm/, backend/app/editor/ | call_llm, 사용량 로그, 설정 편집기, 버전·롤백 |
| W3 | backend/app/blocks/ledger_input/ | sms_parse, csv_parse |
| W4 | backend/app/blocks/ledger_ai/ | receipt_extract, categorize, save_transactions |
| W5 | backend/app/blocks/ledger_report/ | weekly_report, monthly_report, budget_alert |
| W6 | backend/app/blocks/schedule/, apps/mobile/src/notifications/ | schedule_plan, 로컬 알림 동기화 |
| W7 | apps/mobile/app/ | 모든 화면 |
| W8 | 전체 (통합 단계) | 통합, E2E 테스트, 교차 리뷰 |

블록별 이름·입력 키·출력 키·config 필드 표는 W0에서 이 파일에 추가한다.

## 공용 계약 파일 (W0 작성, 이후 임의 변경 금지)

| 파일 | 내용 |
|---|---|
| `backend/app/engine/block.py` | `RunContext`, `Block`, `@register_block`, `BLOCK_REGISTRY`, `merge_step_output`, `AgentConfig`·트리거 스키마, `validate_agent_config`, `build_agent_config_json_schema` |
| `backend/app/schemas/data.py` | 공통 데이터 키(`DataKey`)와 값 타입(`TransactionCandidate`, `PushItem`, `NotificationPlanItem`, `InputFile`) |
| `backend/app/schemas/*.py` | API 요청/응답 스키마 |
| `backend/app/models.py`, `backend/alembic/` | DB 모델, 마이그레이션 |
| `backend/app/llm/__init__.py` | `call_llm` 시그니처, `LLMUnavailable`, 메시지 타입 (본문 구현은 W2) |
| `backend/app/db.py`, `backend/app/deps.py` | DB 세션, `UTCDateTime`, 현재 사용자 의존성 |

바꿔야 하면 코드는 그대로 두고 PR 본문 "인터페이스 변경 요청"에 적는다.

## 라우터 구현 담당

W8에서 아래 라우터를 전체 FastAPI 앱에 연결하고 HTTP 통합 테스트로 검증한다.

| 파일 | 엔드포인트 | 담당 |
|---|---|---|
| `routers/auth.py` | `POST /auth/device`, `PUT /auth/push-token` | W0 (구현 완료) |
| `routers/templates.py` | `GET /templates`, `GET /templates/{key}` | W0 (구현 완료) |
| `routers/agents.py` | `/agents` CRUD | W1·W8 |
| `engine/api.py` | `/agents/{id}/run`, `/agents/{id}/run/upload`, `/agents/{id}/runs` | W1·W8 |
| `routers/blocks.py` | `GET /blocks` 블록 이름·한국어 설명·설정 JSON Schema | W8 |
| `routers/agent_edit.py` | `/agents/{id}/edit/propose`, `/edit/confirm`, `/versions`, `/rollback` | W2 |
| `routers/usage.py` | `GET /usage/summary` | W2 |
| `routers/transactions.py` | `/transactions` CRUD, `POST /transactions/confirm` | W4 |
| `routers/reports.py` | `GET /reports/weekly`, `GET /reports/monthly` | W5 |
| `routers/schedule.py` | `/courses` CRUD, `/assignments` CRUD, `GET /notifications/plan` | W6 |

## 블록 계약

블록 파일은 담당 폴더(`backend/app/blocks/<폴더>/`)에 두면 `load_blocks()`가 자동 등록한다.
작성 예시: `backend/app/blocks/echo.py`. config 필드는 초안이며 담당 워커가 확정하되,
템플릿(`backend/app/templates/*.json`)에 쓰인 필드 이름은 유지한다.

| 블록명 | 담당 | 입력 키 | 출력 키 | config 필드 초안 |
|---|---|---|---|---|
| `sms_parse` | W3 | `sms_text`, `transactions` | `transactions` | `ignore_keywords: list[str] = []` (광고·인증 문자 제외), `default_payment_method: str \| None = None` |
| `csv_parse` | W3 | `statement_file`, `transactions` | `transactions` | `card_company: str \| None = None` (None이면 헤더로 자동 감지), `encoding: str \| None = None` (None이면 utf-8 → cp949 순 시도) |
| `receipt_extract` | W4 | `receipt_image`, `transactions` | `transactions` | `default_payment_method: str \| None = None` (LLM `vision` 사용, 후보에 `confidence` 채움) |
| `categorize` | W4 | `transactions` | `transactions` | `use_llm: bool = True` (CategoryRule 먼저, 남은 것만 LLM `small`), `categories: list[str] = ["식비","카페","교통","쇼핑","생활","문화","의료","교육","기타"]` |
| `save_transactions` | W4 | `transactions` | `saved_transaction_ids`, `pending` | `min_confidence: float = 0.7` (미만이거나 필수값 없음 → `pending`), dedup_hash 중복은 건너뜀 |
| `weekly_report` | W5 | `push` | `report`, `push` | `top_merchants: int = 3`, `compare_prev_week: bool = True` (일요일 21시 schedule 출력으로 실행) |
| `monthly_report` | W5 | `push` | `report`, `push` | `top_merchants: int = 5` |
| `budget_alert` | W5 | `saved_transaction_ids`, `push` | `push` | `monthly_budget: int` (원), `thresholds_percent: list[int] = [80, 100]` (같은 달 같은 임계값은 한 번만) |
| `schedule_plan` | W6 | (없음. DB의 courses·assignments를 읽음) | `notifications` | `days_ahead: int = 7`, `assignment_remind_before_hours: list[int] = [72, 24, 3]`, `briefing_enabled: bool = True`, `briefing_time: str = "08:00"`, `briefing_on_weekends: bool = False` (NotificationPlan 테이블을 계획으로 교체. 수업 알림은 `Course.notify_before_min`, 최대 180분) |
| `echo` | W0 | `message` | `echo` | `prefix: str = ""` (예시·테스트용) |

### 공통 데이터 키 규칙

정의: `backend/app/schemas/data.py`의 `DataKey`. 키 이름 문자열을 직접 쓰지 말고 상수를 쓴다.

| 키 | 타입 | 의미 |
|---|---|---|
| `sms_text` | `str` | 결제 문자 원문. 여러 건이면 빈 줄로 구분 (manual_input) |
| `statement_file` | `InputFile` | 카드사 CSV·엑셀 (manual_input, `/agents/{id}/run/upload`) |
| `receipt_image` | `InputFile` | 영수증 사진 (manual_input, `/agents/{id}/run/upload`) |
| `transactions` | `list[TransactionCandidate]` | 저장 전 거래 후보 목록 |
| `parse_failures` | `list[ParseFailure]` | 읽지 못한 문자의 순번(1부터)과 사유 |
| `pending` | `list[TransactionCandidate]` | 사용자 확인이 필요한 후보. 앱이 보여주고 `POST /transactions/confirm`으로 확정 |
| `saved_transaction_ids` | `list[int]` | 이번 실행에서 저장된 거래 id |
| `report` | `dict` | 리포트 블록의 구조화된 결과(`WeeklyReport`/`MonthlyReport` 형태) |
| `push` | `list[PushItem]` | 서버가 보낼 푸시 항목 목록. 실행이 끝나면 엔진(W1)이 발송 |
| `notifications` | `list[NotificationPlanItem]` | 폰 로컬 알림 계획. 폰은 `GET /notifications/plan`으로 동기화 |

1. 블록은 자기 `output_keys`에 있는 키만 담은 dict를 반환하고, 엔진은 그것을 data에 덮어쓴다.
2. 목록 키(`transactions`, `pending`, `push`, `notifications`)에 항목을 추가하는 블록은 기존 값을
   읽어 이어붙인 전체 목록을 반환한다. 다른 블록이 넣은 항목을 지우지 않는다.
3. 입력 블록(`sms_parse`, `csv_parse`, `receipt_extract`)은 자기 입력 키가 data에 없으면 `{}`를
   반환한다. 그래서 템플릿에 입력 블록을 모두 나열해도 들어온 입력만 처리된다.
4. 금액은 원 단위 정수(`strict`), 취소는 음수. 시각은 UTC aware datetime.
5. trigger가 있는 출력(예: `weekly_report`)은 그 시각에 단독 실행되므로 data가 빈 dict로 시작한다.
   이런 블록은 필요한 데이터를 DB에서 직접 읽는다.
