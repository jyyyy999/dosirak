"""LLM 설정. 환경변수(또는 .env)에서 읽는다. 변수 목록은 리포 루트 `.env.example` 참고.

- LLM_PROVIDER: anthropic | openai
- ANTHROPIC_API_KEY / OPENAI_API_KEY: 고른 프로바이더의 키. 없으면 call_llm이 LLMUnavailable.
- LLM_MODEL_SMALL / LLM_MODEL_VISION / LLM_MODEL_SMART: model_tier → 모델 이름.
  비우면 프로바이더별 기본값(DEFAULT_MODELS)을 쓴다. 단가는 pricing.toml에 있어야 비용이 기록된다.
  예: LLM_MODEL_SMART=claude-sonnet-5-5 로 smart 등급(편집기·말로 반찬 만들기 등) 전체를 Sonnet으로.
- LLM_MODEL_COMPOSE: 말로 반찬 만들기(block="composer")만 따로 쓸 모델. 비우면 smart 등급 모델.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.llm import ModelTier

Provider = Literal["anthropic", "openai"]

# call_llm의 block 이름 → 그 호출만 따로 모델을 정하는 설정 필드(비어 있으면 등급 모델).
BLOCK_MODEL_FIELDS: dict[str, str] = {"composer": "llm_model_compose"}

DEFAULT_MODELS: dict[Provider, dict[ModelTier, str]] = {
    "anthropic": {
        "small": "claude-haiku-5-5",
        "vision": "claude-opus-5-5",
        "smart": "claude-opus-5-5",
    },
    "openai": {
        "small": "gpt-5.4-mini",
        "vision": "gpt-5.5",
        "smart": "gpt-5.5",
    },
}


class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(
        # app/config.py와 같은 규칙: backend/에서 실행하면 리포 루트 .env, backend/.env 순서.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: Provider = "anthropic"
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    llm_model_small: str | None = None
    llm_model_vision: str | None = None
    llm_model_smart: str | None = None
    llm_model_compose: str | None = None
    # 요청 하나의 제한 시간(초). SDK가 429·5xx·연결 오류를 기본 2회 재시도한다.
    llm_timeout_seconds: float = 120.0
    # 응답 최대 토큰. 생각(thinking) 토큰도 여기에 포함되므로 넉넉하게 둔다.
    llm_max_output_tokens: int = 16000

    def model_for(self, tier: ModelTier, block: str | None = None) -> str:
        """model_tier에 해당하는 모델 이름. 환경변수가 비어 있으면 프로바이더 기본값.

        block에 따로 정한 모델(BLOCK_MODEL_FIELDS)이 있으면 그 모델이 등급보다 앞선다.
        """
        field = BLOCK_MODEL_FIELDS.get(block or "")
        override: str | None = getattr(self, field) if field else None
        if override and override.strip():
            return override.strip()
        configured = {
            "small": self.llm_model_small,
            "vision": self.llm_model_vision,
            "smart": self.llm_model_smart,
        }[tier]
        if configured and configured.strip():
            return configured.strip()
        return DEFAULT_MODELS[self.llm_provider][tier]

    def api_key(self) -> str | None:
        """고른 프로바이더의 API 키. 비어 있으면 None."""
        secret = self.anthropic_api_key if self.llm_provider == "anthropic" else self.openai_api_key
        if secret is None:
            return None
        value = secret.get_secret_value().strip()
        return value or None


@lru_cache
def get_llm_settings() -> LLMSettings:
    return LLMSettings()
