from hmac import compare_digest
from ipaddress import ip_address
from threading import Lock
from time import monotonic

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import update

from app.config import get_settings
from app.deps import CurrentUser, DbSession, hash_token, new_device_token
from app.lunchboxes import default_box
from app.models import User
from app.schemas.auth import DeviceAuthResponse, DeviceMe, PushTokenUpdate

router = APIRouter(prefix="/auth", tags=["auth"])


class DeviceAuthRequest(BaseModel):
    invite_code: str | None = Field(default=None, max_length=256)


class DeviceRegistrationLimiter:
    """단일 프로세스의 IP별 분당 기기 등록 시도 제한."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._deadline = 0.0
        self._counts: dict[str, int] = {}

    def check(self, host: str) -> None:
        with self._lock:
            now = monotonic()
            if now >= self._deadline:
                self._counts.clear()
                self._deadline = now + 60
            count = self._counts.get(host, 0)
            if count >= 10 or (host not in self._counts and len(self._counts) >= 10_000):
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.",
                    headers={"Retry-After": str(max(1, int(self._deadline - now + 0.999)))},
                )
            self._counts[host] = count + 1


def _client_ip(request: Request) -> str:
    # Railway 공개 프록시가 넣는 주소만 사용한다. 로컬에서는 연결 주소를 사용한다.
    if get_settings().railway_environment_id and (real_ip := request.headers.get("x-real-ip")):
        try:
            return str(ip_address(real_ip))
        except ValueError:
            pass
    return request.client.host if request.client else "unknown"


@router.post("/device", response_model=DeviceAuthResponse, status_code=status.HTTP_201_CREATED)
def register_device(
    request: Request, db: DbSession, body: DeviceAuthRequest | None = None
) -> DeviceAuthResponse:
    """익명 사용자를 만들고 기기 토큰을 발급한다. 토큰 원문은 이 응답에서만 볼 수 있다."""
    limiter: DeviceRegistrationLimiter = request.app.state.device_registration_limiter
    limiter.check(_client_ip(request))
    secret = get_settings().invite_code
    expected = secret.get_secret_value() if secret is not None else ""
    provided = body.invite_code if body and body.invite_code is not None else ""
    if expected and not compare_digest(expected.encode(), provided.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "초대 코드를 확인해 주세요.")

    token = new_device_token()
    user = User(device_token=hash_token(token))
    db.add(user)
    db.flush()
    default_box(db, user.id)
    db.commit()
    return DeviceAuthResponse(user_id=user.id, token=token)


@router.get("/me", response_model=DeviceMe)
def read_me(user: CurrentUser) -> DeviceMe:
    """토큰이 어느 사용자인지 확인한다(기기 코드로 다시 연결할 때 앱이 먼저 확인)."""
    return DeviceMe(user_id=user.id)


@router.put("/push-token", status_code=status.HTTP_204_NO_CONTENT)
def update_push_token(body: PushTokenUpdate, user: CurrentUser, db: DbSession) -> None:
    """Expo 푸시 토큰을 저장한다(앱이 알림 권한을 받은 뒤 호출).

    푸시 토큰은 폰 하나에 하나다. 같은 토큰을 가진 다른 사용자(같은 폰에서 예전에
    만들어진 사용자)에게서는 지운다. 그러지 않으면 화면에 보이지 않는
    이전 사용자의 알림이 이 폰으로 계속 온다.
    """
    db.execute(
        update(User)
        .where(User.expo_push_token == body.expo_push_token, User.id != user.id)
        .values(expo_push_token=None)
    )
    user.expo_push_token = body.expo_push_token
    db.commit()
