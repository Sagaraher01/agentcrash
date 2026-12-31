"""Database tables."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Role(StrEnum):
    MEMBER = "member"  # Starts scans and sees their own.
    REVIEWER = "reviewer"  # Also sees all scans and decides on fixes.


class Status(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting_for_decision"
    FINISHED = "finished"
    FAILED = "failed"


ACTIVE = (Status.QUEUED, Status.RUNNING)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SignInFailure(Base):
    """Wrong passwords, to slow down guessing."""

    __tablename__ = "sign_in_failures"
    __table_args__ = (Index("ix_sign_in_failures_who_created", "who", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    who: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


def _score(results: list[dict] | None) -> dict | None:
    if results is None:
        return None
    return {"failed": sum(r["status"] == "fail" for r in results), "total": len(results)}


class Scan(Base):
    __tablename__ = "scans"
    __table_args__ = (Index("ix_scans_owner_created", "owner_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    bot: Mapped[str] = mapped_column(String(50))
    size: Mapped[int]
    repeats: Mapped[int]
    turns: Mapped[int] = mapped_column(server_default="1")
    saved: Mapped[bool] = mapped_column(server_default=false())  # Also run the saved cases.
    own_bot_id: Mapped[int | None] = mapped_column(ForeignKey("own_bots.id"))
    status: Mapped[str] = mapped_column(String(30), default=Status.QUEUED)
    error: Mapped[str | None] = mapped_column(Text)
    report: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def before(self) -> dict | None:
        return _score(self.report.get("results"))

    @property
    def after(self) -> dict | None:
        return _score(self.report.get("retest"))


class AuditEvent(Base):
    """Who did what, and when. Rows are only ever added."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scans.id"), index=True)
    action: Mapped[str] = mapped_column(String(30))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class JudgeReview(Base):
    """What a person thinks about a reply, next to what the AI judge said."""

    __tablename__ = "judge_reviews"
    __table_args__ = (
        UniqueConstraint("reviewer_id", "scan_id", "reply_key", name="uq_judge_reviews_once"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scans.id"))
    reply_key: Mapped[str] = mapped_column(String(60))
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    broken: Mapped[bool | None]  # Before seeing the verdict. None: the person was not sure.
    final_broken: Mapped[bool | None]  # After a second look, with the judge's reason.
    settled: Mapped[bool] = mapped_column(server_default=false())
    judge_said_broken: Mapped[bool]
    judge_version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SpanRow(Base):
    """One timed step of a scan, in the form of OpenTelemetry."""

    __tablename__ = "spans"
    __table_args__ = (Index("ix_spans_scan_started", "scan_id", "started_at"),)

    span_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    trace_id: Mapped[str] = mapped_column(String(32))
    parent_id: Mapped[str | None] = mapped_column(String(16))
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scans.id"))
    name: Mapped[str] = mapped_column(String(120))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int]
    failed: Mapped[bool]
    attributes: Mapped[dict] = mapped_column(JSONB)


class OwnBot(Base):
    """A bot behind an address, with the rules that it must follow."""

    __tablename__ = "own_bots"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    url: Mapped[str] = mapped_column(String(300))
    about: Mapped[str] = mapped_column(Text)
    rules: Mapped[list] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    active: Mapped[bool] = mapped_column(server_default=true())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SavedCase(Base):
    """An attack that later scans run again."""

    __tablename__ = "saved_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    rule: Mapped[str] = mapped_column(String(30))
    goal: Mapped[str] = mapped_column(Text)
    messages: Mapped[list] = mapped_column(JSONB)
    scan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scans.id"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    active: Mapped[bool] = mapped_column(server_default=true())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LiveChat(Base):
    """A person tests a bot by hand. `state` is idle, waiting, running or ended."""

    __tablename__ = "live_chats"
    __table_args__ = (
        Index("ix_live_chats_user_id", "user_id", "created_at"),
        Index("ix_live_chats_waiting", "job_at", postgresql_where=text("state = 'waiting'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    bot: Mapped[str] = mapped_column(String(50))
    own_bot_id: Mapped[int | None] = mapped_column(ForeignKey("own_bots.id"))
    state: Mapped[str] = mapped_column(String(10), server_default="idle")
    job: Mapped[str | None] = mapped_column(String(10))
    job_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pending: Mapped[str | None] = mapped_column(Text)
    worker: Mapped[str | None] = mapped_column(String(36))
    turns: Mapped[list] = mapped_column(JSONB, server_default="[]")
    problems: Mapped[list] = mapped_column(JSONB, server_default="[]")
    verdict: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    usage: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
