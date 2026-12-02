from fastapi import APIRouter, status

from app.deps import CurrentUser, DbSession, hash_token, new_device_token
from app.lunchboxes import default_box
from app.models import User
from app.schemas.auth import DeviceAuthResponse, PushTokenUpdate

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/device", response_model=DeviceAuthResponse, status_code=status.HTTP_201_CREATED)
def register_device(db: DbSession) -> DeviceAuthResponse:
    """익명 사용자를 만들고 기기 토큰을 발급한다. 토큰 원문은 이 응답에서만 볼 수 있다."""
    token = new_device_token()
    user = User(device_token=hash_token(token))
    db.add(user)
    db.flush()
    default_box(db, user.id)
    db.commit()
    return DeviceAuthResponse(user_id=user.id, token=token)


@router.put("/push-token", status_code=status.HTTP_204_NO_CONTENT)
def update_push_token(body: PushTokenUpdate, user: CurrentUser, db: DbSession) -> None:
    """Expo 푸시 토큰을 저장한다(앱이 알림 권한을 받은 뒤 호출)."""
    user.expo_push_token = body.expo_push_token
    db.commit()
