# dosirak 작업 규칙

## 프로젝트
하루를 같이 하는 앱. 흩어진 기록과 루틴(지출, 할 일, 수업, 운동, 알바 등)이 하나의 하루로 이어져 먼저 챙겨준다.
기능은 따로 노는 앱이 아니라 같은 기록을 공유하는 조각들로 만든다.

Expo 앱 + FastAPI 서버. 1인 개발 MVP, 사용자는 개발자 본인.

## 용어표

사용자에게 보이는 문구에는 오른쪽 용어만 쓴다. 개발 용어를 노출하지 않는다.

| 개발 용어 | 사용자 용어 |
| --- | --- |
| 카테고리(Lunchbox) | 도시락 |
| 에이전트(Agent) | 반찬 |
| 블록(Block) | 재료 |
| 컬렉션(Collection) / 기록(Record) | 냉장고 / 기록 |
| 템플릿(Template) | 레시피 |

재료 이름은 비유 없이 기능 그대로 쓴다(알림, 조건, 계속 알림, 계산, 요약 등).

## 아키텍처 원칙 (어기지 말 것)
- 기능은 범용 블록 또는 컬렉션 옵션으로 만든다. "앱"은 템플릿 JSON 조합으로만 만든다.
- 특정 템플릿 전용 블록·API·화면을 만들지 않는다. 불가피한 도메인 규칙(예: 노동법 계산)은 조합 가능한 블록으로 만들고 PR에 사유를 적는다.
- 사용자 정의 계산은 계산식 문법으로만 표현한다. 코드 생성·eval 금지.
- 에이전트 = 블록 조합 + 설정(JSON). 블록은 미리 작성된 함수이고, 실행 엔진은 설정의 steps를 순서대로 실행한다.
- 실행 중에 LLM이 코드를 생성하거나 다음 행동을 스스로 결정하지 않는다. LLM은 (1) 설정 수정안 생성 (2) 블록 내부 도구 호출에만 쓴다.
- 설정 변경은 항상 수정안 → diff 미리보기 → 사용자 확인 → 새 버전 저장 순서로 한다. 롤백이 가능해야 한다.
- 서버: LLM 호출, 데이터 원본, 에이전트 실행, 예약 작업, 푸시. 폰: 입력, 로컬 알림, 오프라인 입력 큐.
- 데이터는 사용자가 직접 넘긴다(결제 문자, 카드사 CSV·엑셀, 영수증 사진). 금융사·외부 사이트 스크래핑 코드는 금지.
- 모든 LLM 호출은 `backend/app/llm/call_llm()`을 거친다. SDK 직접 호출 금지.

## 스택
- apps/mobile: Expo(최신 SDK), Expo Router, TypeScript strict, NativeWind, TanStack Query
- backend: Python 3.12, FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, APScheduler
- DB: SQLite(개발) / PostgreSQL(배포, `DATABASE_URL`).
- 배포: Oracle Cloud 무료 VM + Docker Compose(Postgres·백엔드·Caddy, `deploy/oracle/`). 절차는 `docs/DEPLOY.md` 1-B. 백엔드 컨테이너·워커는 1개만 둔다(예약 작업 중복 방지).

## 작업 방식
- 작업 시작 전에 LESSONS.md를 읽는다. 작업 중 새 함정을 겪었다면 PR에 LESSONS.md 항목 추가를 포함한다.
- 작업 하나 = 브랜치 하나 = PR 하나. main에 직접 push 금지.
- 브랜치 이름: `w{번호}-{짧은설명}` (예: `w3-sms-parser`). 규칙 작업은 `r{번호}-...`
- PR 제목: `[W3] 결제 문자 파서` 같은 형식. PR 본문은 `.github/pull_request_template.md`를 채운다.
- 작업 시작 전 main 최신 상태에서 분기한다. 충돌이 나면 main 기준으로 리베이스해서 직접 해결한다.
- 지시가 애매하면 가장 합리적인 해석으로 진행하고, PR 본문 "판단한 부분"에 무엇을 추측했는지 적는다.
- 작업이 끝나면 브랜치를 원격에 push하고 main 대상 PR을 생성한다.
  PR 생성이 막히면 push만 하고, PR 본문 전체를 마크다운으로 채팅에 출력한 뒤 비교 링크(https://github.com/jyyyy999/dosirak/compare/main...{브랜치명}?expand=1)를 알려준다.

## 담당 범위
- `docs/OWNERSHIP.md`의 내 담당 경로만 수정한다.
- 공용 인터페이스(`backend/app/engine/block.py`, AgentConfig 스키마, DB 모델, `call_llm` 시그니처)는 W0 이후 임의로 바꾸지 않는다.
  바꿔야 하면 코드는 그대로 두고 PR 본문 "인터페이스 변경 요청"에 이유와 제안을 적는다.
- 남의 담당 경로에 필요한 것이 있으면 stub이나 목업으로 대체하고 `TODO(w번호):` 주석을 남긴다.

## 코드 규칙
- 식별자는 영어, 사용자에게 보이는 문구는 한국어. 주석·문서는 한국어도 가능.
- Python: ruff(lint + format), 타입 힌트 필수. TypeScript: strict, eslint, prettier.
- 금액은 원 단위 정수만 사용한다. float 금지. 취소는 음수.
- 모든 DB 조회·수정은 `user_id`로 범위를 제한한다.
- 시간은 DB에 UTC로 저장하고, 표시는 Asia/Seoul 기준으로 한다.
- 커밋 메시지: Conventional Commits (`feat:`, `fix:`, `test:`, `chore:`, `docs:`, `refactor:`)

## 테스트
- 새 블록, 새 API, 새 순수 로직에는 테스트를 같이 작성한다. backend는 pytest, mobile은 Jest.
- 테스트에서 실제 LLM, 실제 외부 네트워크를 호출하지 않는다. 모킹한다.
- PR 올리기 전에 로컬에서 lint와 테스트를 돌리고, 결과를 PR 본문에 붙인다.

## 보안
- API 키, 토큰, `.env`는 절대 커밋하지 않는다. 필요한 변수는 `.env.example`에 키 이름과 설명만 추가한다.
- 업로드 파일은 크기·형식을 검증한다.
- 테스트용 결제 문자 샘플에는 실명, 실제 카드번호를 넣지 않는다.

## 완료 기준
- [ ] 담당 경로 밖 수정 없음
- [ ] lint, 테스트 통과 (CI 초록불)
- [ ] 새 환경변수는 `.env.example`에 반영
- [ ] PR 본문 템플릿 모두 작성
- [ ] 남은 TODO 목록 정리
- [ ] 브랜치 push 완료, PR 생성 또는 PR 본문 + 비교 링크 출력
