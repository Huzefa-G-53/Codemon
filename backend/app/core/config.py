from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    ENV: Literal["development", "test", "production"] = "development"
    SECRET_KEY: str = "codemon-dev-secret-key-change-in-production"
    AUTH_TOKEN_TTL_SECONDS: int = 604800
    DATABASE_URL: str = "postgresql+asyncpg://codemon:codemon@localhost:5432/codemon"
    REDIS_URL: str = "redis://localhost:6379/0"
    OMNIROUTE_BASE_URL: str = "http://localhost:20128/v1"
    OMNIROUTE_API_KEY: str = ""
    MENTOR_MODE: Literal["live", "mock"] = "live"
    OMNIROUTE_MODEL: str = "qwen/qwen-2.5-coder-32b-instruct"
    MENTOR_MODEL: str | None = None
    MENTOR_CONVERSATIONAL_MODEL: str | None = None
    OMNIROUTE_MAX_TOKENS: int = 1400
    OMNIROUTE_TEACH_MAX_TOKENS: int = 2500
    SANDBOX_MODE: Literal["docker", "mock"] = "docker"
    SANDBOX_DOCKER_IMAGE: str = "codemon-sandbox:latest"
    SANDBOX_MAX_OUTPUT_CHARS: int = 16384
    SANDBOX_MAX_CONCURRENT: int = 4
    CODEMON_UNLOCK_ALL_NODES: bool = False
    SKILL_TREE_UNLOCK_ALL: bool = False

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
