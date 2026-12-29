"""Settings from environment variables. Missing secrets stop the service at start."""

from functools import lru_cache
from pathlib import Path
from typing import Self
from urllib.parse import quote

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTCRASH_")

    # Give the whole URL, or the parts as AWS stores them.
    database_url: str = ""  # postgresql://user:password@host/name
    db_host: str = ""
    db_name: str = "agentcrash"
    db_user: str = ""
    db_password: str = ""
    # Added by `admin migrate` when the user table is empty, so a new server can be used.
    first_user: str = ""
    first_password: str = ""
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
    # Behind a gateway, the header in which only the gateway writes the caller's address.
    client_address_header: str = ""

    @model_validator(mode="after")
    def build_database_url(self) -> Self:
        if not self.database_url:
            if not (self.db_host and self.db_user and self.db_password):
                raise ValueError("set AGENTCRASH_DATABASE_URL or the AGENTCRASH_DB_ values")
            login = f"{quote(self.db_user, safe='')}:{quote(self.db_password, safe='')}"
            self.database_url = (
                f"postgresql://{login}@{self.db_host}/{self.db_name}?sslmode=require"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
