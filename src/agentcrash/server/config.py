"""Settings from environment variables. Missing secrets stop the service at start."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTCRASH_")

    database_url: str  # postgresql://user:password@host/name
    jwt_secret: str = Field(min_length=32)
    jwt_minutes: int = 60
    queue_url: str
    aws_region: str = "ap-south-1"
    aws_endpoint_url: str | None = None  # Only for the local queue.
    max_deliveries: int = 3
    max_active_scans: int = 2
    case_file: Path = Path("/app/cases/refund_bot.json")
    bot_model: str = "claude-haiku-5-5"
    helper_model: str = "claude-sonnet-5-6"


@lru_cache
def get_settings() -> Settings:
    return Settings()
