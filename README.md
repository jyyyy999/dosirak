# dosirak

입맛대로 만드는 나만의 에이전트 앱 (Expo + FastAPI).

작업 규칙은 [AGENTS.md](AGENTS.md), 담당 경로와 블록 계약은 [docs/OWNERSHIP.md](docs/OWNERSHIP.md)를 따른다.

## 구조

```
backend/        FastAPI 서버 (Python 3.12)
  app/engine/block.py   블록 인터페이스·AgentConfig (핵심 계약)
  app/blocks/           블록 구현 (자동 등록)
  app/llm/              call_llm 래퍼
  app/templates/        에이전트 템플릿 JSON
  app/routers/          API
  alembic/              DB 마이그레이션
apps/mobile/    Expo 앱 (Expo Router, NativeWind, TanStack Query)
```

## 배포

Railway 레플리카와 Uvicorn 워커는 각각 **반드시 1개**로 유지한다. 각 프로세스에서 APScheduler가 실행되므로 프로세스가 늘어나면 알림과 리포트가 중복된다.

[Railway 및 EAS 배포 절차](docs/DEPLOY.md)

## 로컬 실행

환경변수는 `.env.example`을 참고한다(필수 값 없음, 기본은 SQLite).

### backend

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head          # DB 생성/마이그레이션
uvicorn app.main:app --reload # http://localhost:8000/docs
```

lint·테스트:

```bash
ruff check . && ruff format --check . && pytest
```

모델을 바꿨다면 마이그레이션을 만든다: `alembic revision --autogenerate -m "설명"`

### mobile

```bash
cd apps/mobile
npm install
cp ../../.env.example .env    # EXPO_PUBLIC_API_URL만 쓰인다. 실기기면 PC LAN IP로
npm start                     # Expo 개발 서버
```

lint·타입·테스트:

```bash
npm run typecheck && npm run lint && npm test
```

백엔드 API 타입 갱신(백엔드 실행 중일 때):

```bash
npm run gen:api               # → src/api/schema.d.ts
# 다른 주소: OPENAPI_URL=http://192.168.0.10:8000/openapi.json npm run gen:api
```
