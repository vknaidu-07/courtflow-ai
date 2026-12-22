from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = Field(default="development", validation_alias="APP_ENV")
    demo_mode: bool = Field(default=False, validation_alias="DEMO_MODE")
    ai_provider: str = Field(default="live", validation_alias="AI_PROVIDER")
    database_url: str | None = Field(default=None, validation_alias="DATABASE_URL")
    migration_database_url: str | None = Field(
        default=None, validation_alias="MIGRATION_DATABASE_URL"
    )
    session_ttl_minutes: int = Field(default=480, validation_alias="SESSION_TTL_MINUTES")
    session_idle_timeout_minutes: int = Field(
        default=30, validation_alias="SESSION_IDLE_TIMEOUT_MINUTES"
    )
    cookie_secure: bool = Field(default=False, validation_alias="COOKIE_SECURE")
    seed_dev_password: str | None = Field(default=None, validation_alias="SEED_DEV_PASSWORD")
    free_llm_api_key: str | None = Field(default=None, validation_alias="FREE_LLM_API_KEY")
    free_llm_base_url: str | None = Field(default=None, validation_alias="FREE_LLM_BASE_URL")
    free_llm_model: str = Field(default="gpt-4o-mini", validation_alias="FREE_LLM_MODEL")
    google_client_id: str | None = Field(default=None, validation_alias="GOOGLE_CLIENT_ID")
    google_client_secret: str | None = Field(default=None, validation_alias="GOOGLE_CLIENT_SECRET")
    google_redirect_uri: str = Field(
        default="http://127.0.0.1:8000/auth/google/callback",
        validation_alias="GOOGLE_REDIRECT_URI",
    )
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("ai_provider")
    @classmethod
    def validate_ai_provider(cls, value: str) -> str:
        if value not in {"live", "mock"}:
            raise ValueError("AI_PROVIDER must be live or mock")
        return value

    @field_validator("app_env")
    @classmethod
    def validate_app_env(cls, value: str) -> str:
        if value not in {"simulation", "development", "production"}:
            raise ValueError("APP_ENV must be simulation, development, or production")
        return value

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str | None, info) -> str | None:
        if info.data.get("app_env") in {"simulation", "production"} and not value:
            raise ValueError("DATABASE_URL is required for APP_ENV simulation or production")
        return value

@lru_cache
def get_settings() -> Settings:
    return Settings()
