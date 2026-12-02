"""도시락 변경은 사용자 단위로 직렬화한다."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Lunchbox, User


def lock_owner(db: Session, user_id: int) -> None:
    db.execute(update(User).where(User.id == user_id).values(id=User.id))


def default_box(db: Session, user_id: int) -> Lunchbox:
    # 사용자의 첫 도시락은 이름과 순서가 바뀌어도 기본 도시락이다.
    box = db.scalar(
        select(Lunchbox).where(Lunchbox.user_id == user_id).order_by(Lunchbox.id).limit(1)
    )
    if box is None:
        box = Lunchbox(user_id=user_id, name="기본 도시락")
        db.add(box)
        db.flush()
    return box
