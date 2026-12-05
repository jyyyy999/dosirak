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
| G0 | backend/app/records/, backend/app/routers/collections.py, backend/app/schemas/collections.py | 범용 기록 저장소 계약: `AgentConfig.collections`, Collection·Record 모델, 동기화, `validate_record`, 기록 API, RunContext 기록 헬퍼 (오케스트레이터 승인으로 block.py·models·editor 변경 포함) |
| G1 | backend/app/blocks/generic/ | 범용 블록: text_input, llm_extract, llm_summarize, save_records, digest_report |
| G2 | backend/app/blocks/reminder/, apps/mobile/src/notifications/ | recurring_reminder, 반복 알림의 로컬 알림 동기화 |
| G3 | apps/mobile/app/collections/, apps/mobile/src/features/collections/ | 컬렉션 목록·기록 입력·기록 목록·요약 화면 |
| X1 | apps/mobile/app/school-import/, apps/mobile/src/features/school-import/ | 학교 사이트 가져오기(웹뷰 로그인 → 기기에서 일정 읽기 → 확인 후 저장), 학교별 어댑터 레지스트리 |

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
| `backend/app/records/spec.py` | `CollectionSpec`·필드 타입·요약 스키마, 타입 변경 호환 규칙 (G0) |
| `backend/app/records/validation.py` | `validate_record`, `RecordValidationError` (G0) |
| `backend/app/schemas/collections.py` | 기록 API 스키마 (G0) |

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
| `routers/schedule.py` | `/courses` CRUD, `/assignments` CRUD, `POST /assignments/import`(X1), `GET /notifications/plan` | W6 |
| `routers/collections.py` | `GET /collections`, `GET /collections/{id}`, `/collections/{id}/records` CRUD, `GET /collections/{id}/summary` | G0 (구현 완료) |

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
| `text_input` | G1 | `text` | `text` | `max_chars: int = 2000` (넘으면 실패 대신 잘라서 경고), `strip: bool = True`. 입력 키가 없으면 `{}` |
| `llm_extract` | G1 | `text`, `records` | `records` | `collection: str` (대상 컬렉션 key), `instructions: str = ""` (추가 지시), `model_tier: "small"`. 컬렉션 스키마(`ctx.get_collection`)로 구조화 출력 스키마를 만들어 `RecordCandidate`를 이어붙인다. `confidence` 채움. `text`가 없으면 `{}` |
| `save_records` | G1 | `records` | `saved_record_ids`, `records` | `min_confidence: float = 0.7`. `ctx.add_records`로 저장(검증은 `validate_record`로 미리 걸러 한 건 오류가 전체를 막지 않게). 저장 못 한 후보는 `pending_reason`을 채워 `records`에 남긴다 |
| `llm_summarize` | G1 | (없음. `ctx.query_records`로 읽음) | `summary` | `collection: str`, `period: "day"\|"week"\|"month" = "week"`, `style: str = ""`, `max_chars: int = 300`. LLM `small`. `LLMUnavailable`이면 display.summaries 수치로 만든 문장으로 대체 |
| `digest_report` | G1 | `summary`, `push` | `push` | `collection: str`, `period: "day"\|"week"\|"month" = "week"`, `title: str = ""` (비면 "{컬렉션 이름} {기간} 요약"). `summary`가 없으면 display.summaries 집계만으로 본문을 만든다. 딥링크 `dosirak://collections/{id}`. schedule trigger 출력으로 쓰면 data가 비어 있으므로 집계만 쓴다 |
| `recurring_reminder` | G2 | (없음) | `notifications` | `times: list[str] = ["21:00"]` (Asia/Seoul HH:MM), `weekdays: list[str] = ["mon",…,"sun"]`, `title: str`, `body: str = ""`, `collection: str \| None = None` (있으면 딥링크 `dosirak://collections/{id}/new`), `days_ahead: int = 7`. plan_id는 `reminder:{agent_id}:{YYYY-MM-DD}T{HH:MM}` |

> G1·G2 config 필드는 초안이다. 확정은 담당 워커가 하되 블록 이름과 입출력 키는 유지한다.
> **주의(G2)**: 현재 `schedule_plan`의 `replace_plan`은 사용자의 NotificationPlan 전체를 교체한다.
> 반복 알림을 같은 테이블에 넣으려면 교체 범위를 plan_id 접두어별로 나누는 변경이 필요하다
> (W6 경로라 G2 PR "인터페이스 변경 요청"에 적는다).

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
| `text` | `str` | 사용자가 입력한 자유 텍스트 (manual_input `accepts: ["text"]`) |
| `records` | `list[RecordCandidate]` | 저장 전 기록 후보. `collection`(컬렉션 key), `occurred_at`(없으면 실행 시각), `data`, `confidence`, `pending_reason` |
| `saved_record_ids` | `list[int]` | 이번 실행에서 저장된 기록 id |
| `summary` | `str` | 요약 블록이 만든 사람이 읽는 요약문 |

1. 블록은 자기 `output_keys`에 있는 키만 담은 dict를 반환하고, 엔진은 그것을 data에 덮어쓴다.
2. 목록 키(`transactions`, `pending`, `records`, `push`, `notifications`)에 항목을 추가하는 블록은 기존 값을
   읽어 이어붙인 전체 목록을 반환한다. 다른 블록이 넣은 항목을 지우지 않는다.
3. 입력 블록(`sms_parse`, `csv_parse`, `receipt_extract`, `text_input`, `llm_extract`)은 자기 입력 키가 data에 없으면 `{}`를
   반환한다. 그래서 템플릿에 입력 블록을 모두 나열해도 들어온 입력만 처리된다.
4. 금액은 원 단위 정수(`strict`), 취소는 음수. 시각은 UTC aware datetime.
5. trigger가 있는 출력(예: `weekly_report`)은 그 시각에 단독 실행되므로 data가 빈 dict로 시작한다.
   이런 블록은 필요한 데이터를 DB에서 직접 읽는다.

## 범용 기록 저장소 (G0)

새 앱은 템플릿 JSON 하나로 만든다: `collections`(무엇을 기록하나) + `steps`·`outputs`(어떻게 넣고 보여주나).
스키마는 `backend/app/records/spec.py`, 예시는 `backend/tests/records/helpers.py`의 `WORKOUT_COLLECTION`.

```json
"collections": [{
  "key": "workout", "name": "운동 기록",
  "fields": [
    {"key": "exercise", "label": "종목", "type": "text", "required": true},
    {"key": "weight", "label": "무게", "type": "number", "unit": "kg"},
    {"key": "minutes", "label": "운동 시간", "type": "duration_min"}
  ],
  "display": {
    "primary_field": "exercise",
    "summaries": [{"field": "minutes", "agg": "sum", "period": "week", "label": "이번 주 운동"}]
  }
}]
```

| 항목 | 규칙 |
|---|---|
| 필드 타입 | `text`, `number`(정수·실수), `integer`, `bool`, `date`(YYYY-MM-DD), `datetime`(tz 필수, UTC로 저장), `select`(options 필수), `tags`(options 선택), `duration_min`(0 이상 정수 분) |
| 금액 | 단위가 `원`이면 `integer`만 허용(설정 검증에서 거부) |
| key | 컬렉션·필드 key는 snake_case, 바꾸지 않는다. `id`·`occurred_at`·`source`·`created_at`·`updated_at`는 필드 key로 못 쓴다 |
| 동기화 | 에이전트 생성·버전 확정·롤백 때 `Collection` 행 생성·갱신. 설정에서 빠진 필드는 저장된 스키마에 `hidden: true`로 남고 데이터는 유지. 빠진 컬렉션은 `archived`(읽기·삭제만) |
| 타입 변경 | 허용: integer→number, integer↔duration_min, duration_min→number, select→text. 그 밖은 설정 검증에서 한국어 이유와 함께 거부(숨긴 필드를 같은 key로 다시 넣을 때도) |
| 요약 | `sum`·`avg`·`max`·`min`은 숫자형(number·integer·duration_min)만, `count`는 field가 null이면 기록 수. 기간 경계는 Asia/Seoul(주는 월요일 시작) |

블록은 DB를 직접 만지지 말고 `RunContext`의 헬퍼를 쓴다(모두 user_id·agent_id 범위, flush까지만).

| 헬퍼 | 설명 |
|---|---|
| `ctx.get_collection(key) -> CollectionView \| None` | 이 에이전트의 활성 컬렉션과 저장된 스키마(`spec`, 숨긴 필드 포함) |
| `ctx.add_records(key, items, source="agent") -> list[int]` | items는 필드 dict(시각=`ctx.now`) 또는 `RecordCandidate`. 전부 검증 후 저장, 하나라도 틀리면 `RecordValidationError`(키 `"순번.필드"`)로 아무것도 저장 안 함 |
| `ctx.query_records(key, start=, end=, limit=100, newest_first=True) -> list[RecordOut]` | 보관된 컬렉션도 읽을 수 있다 |
| `validate_record(spec, data, partial=False)` | 미리 거를 때. 정규화된 data 또는 `RecordValidationError.errors = {필드: 사유}` |
