"""'오늘': 모든 도시락의 반찬에서 오늘 항목을 모아 하나의 타임라인과 통합 브리핑으로 만든다.

특정 레시피를 알지 않는다. 읽는 것은 범용 구조뿐이다.
- 냉장고 보기(views)의 오늘·지남 조건, 계속 알림(record_reminder) 설정
- 알림 계획(NotificationPlan), 반찬 실행 결과(AgentRun.output_summary)
"""
