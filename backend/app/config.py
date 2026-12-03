"""앱 설정. 환경변수(또는 .env)에서 읽는다. 변수 목록은 리포 루트 `.env.example` 참고."""

from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

LOCAL_DATABASE_URL = "sqlite:///./dosirak.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # backend/에서 실행하면 리포 루트 .env와 backend/.env를 순서대로 읽는다.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
        hide_input_in_errors=True,
    )

    # 개발: sqlite, 배포(Railway): postgresql://...
    database_url: str = LOCAL_DATABASE_URL
    # development | test | production
    app_env: str = Field("development", validation_alias=AliasChoices("ENV", "APP_ENV"))
    # 브라우저에서 접근을 허용할 출처를 쉼표로 구분한다.
    cors_origins: str = ""
    invite_code: SecretStr | None = None
    daily_llm_limit_krw: int = Field(default=1000, ge=0)
    railway_environment_id: str | None = None
    # 업로드 파일 최대 크기(바이트). 결제 CSV·엑셀·영수증 사진 공통.
    max_upload_bytes: int = 10 * 1024 * 1024

    @field_validator("database_url")
    @classmethod
    def _normalize_postgres_url(cls, value: str) -> str:
        # Railway는 postgres:// 또는 postgresql:// 형태로 준다. 드라이버는 psycopg(3)를 쓴다.
        value = value.strip()
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @model_validator(mode="after")
    def _validate_database(self) -> "Settings":
        self.app_env = self.app_env.strip().lower()
        if self.app_env != "production":
            self.database_url = self.database_url or LOCAL_DATABASE_URL
            return self
        try:
            url = make_url(self.database_url)
        except (ArgumentError, ValueError):
            raise ValueError("ENV=production에서는 PostgreSQL DATABASE_URL이 필요합니다.") from None
        if url.drivername != "postgresql+psycopg" or not url.database:
            raise ValueError("ENV=production에서는 PostgreSQL DATABASE_URL이 필요합니다.")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        return [origin for item in self.cors_origins.split(",") if (origin := item.strip())]


@lru_cache
def get_settings() -> Settings:
    return Settings()
