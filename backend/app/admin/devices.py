"""기기(익명 사용자) 관리 명령. 서버에서만 실행한다(API로 열지 않음).

    docker compose exec backend python -m app.admin.devices list
    docker compose exec backend python -m app.admin.devices reissue --user-id 3

reissue는 그 사용자에게 새 기기 코드를 발급해 한 번만 출력한다. 이전 코드는 더 이상 쓸 수 없다.
앱의 "이 기기 연결이 끊겼어요" 화면에서 이 코드를 넣으면 그 사용자의 기록으로 다시 연결된다.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.deps import hash_token, new_device_token
from app.models import Agent, Record, User


def list_users(db: Session) -> list[dict[str, object]]:
    agents: dict[int, int] = {
        uid: n for uid, n in db.execute(select(Agent.user_id, func.count()).group_by(Agent.user_id))
    }
    records: dict[int, int] = {
        uid: n
        for uid, n in db.execute(select(Record.user_id, func.count()).group_by(Record.user_id))
    }
    rows: list[dict[str, object]] = []
    for user in db.scalars(select(User).order_by(User.id)):
        rows.append(
            {
                "user_id": user.id,
                "created_at": user.created_at.isoformat(timespec="minutes"),
                "push": bool(user.expo_push_token),
                "agents": agents.get(user.id, 0),
                "records": records.get(user.id, 0),
            }
        )
    return rows


def reissue(db: Session, user_id: int) -> str:
    user = db.get(User, user_id)
    if user is None:
        raise SystemExit(f"사용자 {user_id}이(가) 없습니다.")
    token = new_device_token()
    user.device_token = hash_token(token)
    db.commit()
    return token


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.admin.devices")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="사용자별 생성 시각·푸시 여부·반찬/기록 수")
    p_re = sub.add_parser("reissue", help="사용자에게 새 기기 코드 발급")
    p_re.add_argument("--user-id", type=int, required=True)
    args = parser.parse_args(argv)

    with SessionLocal() as db:
        if args.command == "list":
            print("user_id  created_at(UTC)    push  agents  records")
            for row in list_users(db):
                print(
                    f"{row['user_id']:>7}  {row['created_at']:<17}  "
                    f"{'O' if row['push'] else '-':>4}  {row['agents']:>6}  {row['records']:>7}"
                )
        else:
            token = reissue(db, args.user_id)
            print("기기 코드(한 번만 보여요. 앱의 '기기 코드로 다시 연결'에 넣으세요):")
            print(token)
    return 0


if __name__ == "__main__":
    sys.exit(main())
