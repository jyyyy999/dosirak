from pydantic import BaseModel, Field


class DeviceAuthResponse(BaseModel):
    """익명 기기 토큰. 앱은 SecureStore에 저장하고 Authorization: Bearer로 보낸다."""

    user_id: int
    token: str


class PushTokenUpdate(BaseModel):
    expo_push_token: str = Field(min_length=1, max_length=255)


class DeviceMe(BaseModel):
    """현재 토큰의 사용자."""

    user_id: int
