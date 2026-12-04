#!/usr/bin/env bash
# 서버 반영: 최신 main을 받아 다시 빌드하고 띄운다. 마이그레이션은 컨테이너 시작 때 자동 실행된다.
set -euo pipefail
cd "$(dirname "$0")"
git pull --ff-only
docker compose up -d --build
docker image prune -f >/dev/null
docker compose ps
