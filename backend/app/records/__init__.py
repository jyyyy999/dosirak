"""범용 기록 저장소(G0). 템플릿 JSON의 collections만으로 새 앱의 데이터 저장 공간을 만든다.

- spec.py: AgentConfig.collections 스키마(CollectionSpec)와 타입 변경 호환 규칙. 순수 Pydantic.
- validation.py: validate_record(스키마, data) → 정규화된 data 또는 필드별 오류.
- aggregate.py: display.summaries 집계(기간 경계는 Asia/Seoul).
- service.py: Collection 동기화, 기록 추가·조회. RunContext 헬퍼와 API가 이것을 쓴다.

block.py가 spec.py를 import하므로 이 __init__은 아무것도 import하지 않는다(순환 import 방지).
"""
