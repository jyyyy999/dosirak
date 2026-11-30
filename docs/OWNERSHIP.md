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
