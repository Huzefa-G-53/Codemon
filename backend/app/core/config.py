from typing import Literal

from pydantic import Field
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
    OMNIROUTE_MAX_TOKENS: int = 2400
    OMNIROUTE_TEACH_MAX_TOKENS: int = 6144
    OMNIROUTE_COACH_MAX_TOKENS: int = 2400
    OMNIROUTE_TEMPERATURE: float = 0.55
    OMNIROUTE_CONNECT_TIMEOUT_S: float = 15.0
    OMNIROUTE_READ_TIMEOUT_S: float = 90.0
    TTS_PROVIDER: str = "pocket_tts"
    ELEVENLABS_API_KEY: str | None = None
    ELEVENLABS_MODEL_ID: str = "eleven_turbo_v2_5"
    ELEVENLABS_VOICE_MAP: dict[str, str] = Field(
        default_factory=lambda: {
            "study_buddy": "EXAVITQu4vr4xnSDxMaL",
            "oversmart_rival": "ErXwobaYiN019PkySvjV",
            "over_smart_rival": "ErXwobaYiN019PkySvjV",
            "storyteller_prof": "MF3mGyEYCl7XYWbV9V6O",
            "systems_architect": "TxGEqnHWrfWFTfGW9XjX",
        }
    )
    TTS_CLOUD_FALLBACK_TO_LOCAL: bool = True
    TTS_INIT_TIMEOUT_S: float = 60.0
    TTS_QUEUE_WAIT_TIMEOUT_S: float = 15.0
    TTS_FIRST_CHUNK_TIMEOUT_S: float = 15.0
    TTS_INTER_CHUNK_TIMEOUT_S: float = 8.0
    POCKET_TTS_TEMP: float = 0.65
    SANDBOX_MODE: Literal["docker", "mock"] = "docker"
    SANDBOX_DOCKER_IMAGE: str = "codemon-sandbox:latest"
    SANDBOX_MAX_OUTPUT_CHARS: int = 16384
    SANDBOX_MAX_CONCURRENT: int = 4
    BUG_HUNT_LIVE_ENABLED: bool = False
    BUG_HUNT_LIVE_DEADLINE_S: float = 20.0
    BUG_HUNT_LIVE_MAX_CONCURRENT: int = 2
    BUG_HUNT_LIVE_MODEL: str | None = None
    CODEMON_UNLOCK_ALL_NODES: bool = False
    SKILL_TREE_UNLOCK_ALL: bool = False
    CORS_ORIGINS: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
