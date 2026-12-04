# Railway와 EAS 배포

## 1. Railway 백엔드

1. Railway 프로젝트에서 **PostgreSQL** 서비스를 추가한다.
2. 같은 프로젝트에 백엔드 GitHub 서비스를 추가한다. Root Directory는 리포 루트(`/`)로 두고 Config File에 `/railway.toml`을 지정한다. 이 설정이 `backend/Dockerfile`을 선택한다.
3. 백엔드 서비스의 Variables에 아래 값을 설정한다. PostgreSQL 서비스의 이름이 `Postgres`가 아니라면 참조 이름도 바꾼다.
4. 한 리전에 백엔드 레플리카를 **반드시 1개**만 둔다. 컨테이너도 Uvicorn 워커 1개로 실행한다. 각 프로세스의 APScheduler가 같은 예약 작업을 실행하므로 추가 레플리카나 워커는 알림과 리포트를 중복 발송한다.
5. Railway의 Public Networking에서 도메인을 만든다. 배포 로그에서 Alembic이 완료된 다음 Uvicorn이 시작하는지 확인하고 HTTPS 주소의 `GET /health`가 `{"status":"ok"}`를 반환하는지 확인한다. 마이그레이션 실패 시 앱은 시작하지 않는다.

| 환경변수 | 값과 용도 |
| --- | --- |
| `ENV` | `production`. 운영에서는 PostgreSQL 연결이 필수다. |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}`. `postgres://`, `postgresql://`는 psycopg URL로 자동 변환된다. |
| `INVITE_CODE` | 공개 도메인을 열기 전에 추측하기 어려운 URL-safe 코드를 설정한다. 앱 첫 등록 때 입력할 사람에게 따로 전달한다. |
| `CORS_ORIGINS` | 브라우저에서 허용할 출처를 쉼표로 구분해 넣는다. 예시 값은 `https://dosirak.example.com`이다. 네이티브 앱만 쓰면 비워 둔다. |
| `DAILY_LLM_LIMIT_KRW` | 사용자당 하루 비용 한도. 기본 1000원이며 0은 AI 요청을 차단한다. 서울 자정에 다음 날 사용량 집계를 시작한다. |
| `LLM_PROVIDER` | `anthropic`(기본) 또는 `openai`. |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | 선택한 AI 제공자의 키. 음성 받아쓰기를 켤 경우에도 `OPENAI_API_KEY`가 필요하다. |
| `LLM_MODEL_SMALL`, `LLM_MODEL_VISION`, `LLM_MODEL_SMART` | 모델을 바꿀 때 설정한다. 운영 환경에서는 `backend/app/llm/pricing.toml`에 단가가 등록된 모델을 사용한다. |
| `MAX_UPLOAD_BYTES`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_OUTPUT_TOKENS` | 업로드 용량, AI 요청 제한 시간 및 출력 토큰 설정. 기본값은 `.env.example` 참고. |
| `STT_PROVIDER`, `STT_MODEL`, `STT_TIMEOUT_SECONDS`, `STT_MAX_CONCURRENCY`, `NOTION_TOKEN` | 받아쓰기와 노션 내보내기 옵션. 기본값은 `.env.example` 참고. |
| `PORT`, `RAILWAY_ENVIRONMENT_ID` | Railway가 자동 주입한다. `/auth/device`는 Railway 공개 프록시의 클라이언트 IP를 기준으로 분당 10회까지 허용한다. |

AI 제공자의 실제 토큰 사용량은 응답 뒤에 확정된다. 한도에 닿게 한 요청 하나의 비용만큼 누적액이 한도를 넘을 수 있으며, 다음 AI 호출부터 차단한다. 운영 환경에서는 토큰이 사용된 응답의 비용을 최소 1원으로 기록한다. 한도는 `call_llm` 호출에 적용되며, 기존 음성 받아쓰기 비용도 누적액에 포함된다.

[Railway Config as Code](https://docs.railway.com/config-as-code/reference) · [Railway 공개 네트워크](https://docs.railway.com/networking/public-networking/specs-and-limits)

## 1-B. Oracle Cloud 무료 VM (Railway 대신)

`deploy/oracle/`의 Docker Compose로 Postgres, 백엔드, Caddy(HTTPS)를 한 VM에 띄운다. 1GB 메모리 VM(E2.1.Micro)에 맞춰 메모리를 제한했고 스왑 2GB를 전제로 한다. 백엔드 컨테이너는 1개만 둔다(이유는 위 Railway 4번과 같다).

1. OCI 콘솔에서 VM 서브넷의 Security List에 Ingress 규칙 TCP 80, 443(소스 `0.0.0.0/0`)을 추가한다.
2. VM의 방화벽을 연다. Oracle Ubuntu 이미지는 iptables로 22번 외 포트를 막는다.
   ```bash
   sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -m conntrack --ctstate NEW -j ACCEPT
   sudo netfilter-persistent save
   ```
3. Docker를 설치한다: `sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 && sudo usermod -aG docker $USER`. 그다음 SSH에 다시 접속한다.
4. `git clone https://github.com/jyyyy999/dosirak.git ~/dosirak && cd ~/dosirak/deploy/oracle`
5. `cp .env.example .env && chmod 600 .env`를 실행한 뒤 `.env`를 채운다. `DOMAIN`은 도메인이 없으면 `<공인IP를 대시로>.sslip.io`, `POSTGRES_PASSWORD`는 `openssl rand -hex 24`로 만든다. 공개 주소가 열리므로 `INVITE_CODE`를 반드시 넣는다.
6. `docker compose up -d --build`로 띄우고 `docker compose logs -f backend`로 확인한다. Alembic `Running upgrade` 다음 `Application startup complete.`가 나와야 한다. 스케줄러는 이 시작 단계에서 함께 시작된다.
7. `curl https://$DOMAIN/health`가 `{"status":"ok"}`인지 확인한다. 컨테이너에서 외부로 나가는 연결은 `docker compose exec backend python -c "import urllib.request as u; print(u.urlopen('https://api.anthropic.com', timeout=5).status)"`로 확인한다. HTTPError(404 등)가 나오면 정상이고, 시간 초과면 아래 문제 해결을 본다.
8. 백업 cron: `crontab -e`에 `30 18 * * * $HOME/dosirak/deploy/oracle/backup.sh`(매일 03:30 KST)를 넣는다. 백업은 `~/dosirak-backups`에 14일 동안 보관된다.
9. 서버 반영: `~/dosirak/deploy/oracle/deploy.sh`(git pull → 다시 빌드 → 재시작, 마이그레이션 자동 실행).

문제 해결
- 컨테이너에서 외부 연결이 안 되면 Oracle 이미지의 `FORWARD` REJECT 규칙이 Docker 트래픽을 막는 경우다. `sudo iptables -L FORWARD --line-numbers`로 확인하고, `icmp-host-prohibited` REJECT 규칙을 지운 뒤 `sudo netfilter-persistent save`를 실행한다.
- HTTPS 인증서가 안 나오면 1, 2번(80 포트 개방)과 `DOMAIN`이 VM 공인 IP를 가리키는지 확인한다: `docker compose logs caddy`.
- 이 구성에서는 Railway 프록시 헤더를 쓰지 않으므로 `/auth/device` 요청 제한(분당 10회)이 모든 기기에 함께 적용된다. 1인 사용에는 문제없다.
- Always Free 계정은 오랫동안 CPU 사용량이 낮은 VM을 Oracle이 회수할 수 있다. 계정을 종량제(PAYG)로 전환하면 무료 한도 안에서는 비용 없이 이 회수를 피할 수 있다.

## 2. EAS 모바일 빌드

1. `apps/mobile`에서 `npm ci`를 실행한다. Expo 계정으로 `npx eas-cli@latest login` 한 뒤, EAS 프로젝트에 연결되지 않았다면 `npx eas-cli@latest init`을 실행한다.
2. Expo 프로젝트의 **Environment variables**에서 두 EAS 환경에 각각 `EXPO_PUBLIC_API_URL`을 추가한다. `development`에는 개발용 HTTPS 주소를, `preview`에는 앞에서 확인한 Railway HTTPS 주소를 넣는다. 각 빌드 프로필은 이름이 같은 환경을 읽는다. API 주소는 앱에 포함되므로 초대 코드나 API 키를 넣지 않는다.
3. 독립 실행형 Android 테스트 APK는 `npx eas-cli@latest build --platform android --profile preview`로 만든다. 빌드가 끝나면 링크의 APK를 기기에 설치하고 초대 코드로 첫 등록을 확인한다.
4. Metro에 연결하는 개발 빌드는 `npx eas-cli@latest build --platform android --profile development`로 만든다. 설치 후 `npx expo start --dev-client`를 실행한다. 로컬 Metro 개발에서는 `apps/mobile/.env`에 `EXPO_PUBLIC_API_URL`을 넣는다.
5. iOS 실기기용 내부 배포에는 유료 Apple Developer 계정이 필요하다. `npx eas-cli@latest device:create`로 기기를 등록하고 `npx eas-cli@latest build --platform ios --profile preview`로 서명된 빌드를 만든다. Android 패키지와 iOS 번들 ID는 `com.jyyyy999.dosirak`으로 설정되어 있다.

[EAS 빌드 프로필](https://docs.expo.dev/build/eas-json/) · [EAS 환경변수](https://docs.expo.dev/eas/environment-variables/usage/) · [Android APK](https://docs.expo.dev/build-reference/apk/) · [iOS 내부 배포](https://docs.expo.dev/build/internal-distribution/)
