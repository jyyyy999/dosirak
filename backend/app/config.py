"""앱 설정. 환경변수(또는 .env)에서 읽는다. 변수 목록은 리포 루트 `.env.example` 참고."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # backend/에서 실행하면 리포 루트 .env와 backend/.env를 순서대로 읽는다.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 개발: sqlite, 배포(Railway): postgresql://...
    database_url: str = "sqlite:///./dosirak.db"
    # development | test | production
    app_env: str = "development"
    # 업로드 파일 최대 크기(바이트). 결제 CSV·엑셀·영수증 사진 공통.
    max_upload_bytes: int = 10 * 1024 * 1024

    @field_validator("database_url")
    @classmethod
    def _normalize_postgres_url(cls, value: str) -> str:
        # Railway는 postgres:// 또는 postgresql:// 형태로 준다. 드라이버는 psycopg(3)를 쓴다.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
