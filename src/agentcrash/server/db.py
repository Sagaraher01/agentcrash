"""One connection pool per process."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from agentcrash.server.config import get_settings


def driver_url(url: str) -> str:
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


@lru_cache
def get_engine() -> Engine:
    # pool_pre_ping replaces a connection that the database closed while it was idle.
    return create_engine(
        driver_url(get_settings().database_url), pool_size=5, max_overflow=5, pool_pre_ping=True
    )


def new_session() -> Session:
    return sessionmaker(get_engine(), expire_on_commit=False)()


def get_session() -> Iterator[Session]:
    with new_session() as session:
        yield session
