"""The HTTP API."""

import logging
import uuid
from datetime import datetime
from typing import Annotated, Literal

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from agentcrash.bots import BOTS
from agentcrash.server import queue
from agentcrash.server.config import get_settings
from agentcrash.server.db import get_session
from agentcrash.server.models import ACTIVE, AuditEvent, Role, Scan, Status, User
from agentcrash.server.security import authenticate, create_token, current_user, reviewer

log = logging.getLogger(__name__)
app = FastAPI(title="AgentCrash", version="0.1.0")
Db = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]
Reviewer = Annotated[User, Depends(reviewer)]


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


class NewScan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bot: Literal[tuple(BOTS)] = "good"  # type: ignore[valid-type]
    size: int = Field(6, ge=1, le=10, description="How many attacks to write")
    repeats: int = Field(2, ge=1, le=3, description="How often to run each case")


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: bool
    reason: str = Field(min_length=5, max_length=500)


class ScanSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bot: str
    size: int
    repeats: int
    status: Status
    error: str | None
    created_at: datetime
    updated_at: datetime


class ScanDetail(ScanSummary):
    report: dict


def find_scan(session: Session, scan_id: uuid.UUID, user: User) -> Scan:
    scan = session.get(Scan, scan_id)
    # The same answer for "missing" and "not yours", so IDs of other users are not confirmed.
    if scan is None or (scan.owner_id != user.id and user.role != Role.REVIEWER):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan not found")
    return scan


def enqueue(session: Session, scan: Scan, action: str, on_failure: Status) -> None:
    """Send after the commit, so the worker never gets an ID it cannot find."""
    try:
        queue.send(scan.id, action)
    except (BotoCoreError, ClientError) as error:
        log.exception("could not queue scan %s", scan.id)
        scan.status, scan.error = on_failure, "The scan could not be queued"
        session.commit()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The queue is not available, try again"
        ) from error


@app.get("/health")
def health(session: Db) -> dict:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.post("/auth/token")
def sign_in(form: Annotated[OAuth2PasswordRequestForm, Depends()], session: Db) -> Token:
    user = authenticate(session, form.username, form.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password")
    return Token(access_token=create_token(user))


@app.post("/scans", status_code=status.HTTP_202_ACCEPTED)
def start_scan(body: NewScan, user: CurrentUser, session: Db) -> ScanSummary:
    # Lock the user's row, so two requests at once cannot both pass the limit.
    session.execute(select(User.id).where(User.id == user.id).with_for_update())
    active = session.scalar(
        select(func.count()).where(Scan.owner_id == user.id, Scan.status.in_(ACTIVE))
    )
    if active >= get_settings().max_active_scans:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Wait until one of your scans is finished"
        )
    scan = Scan(owner_id=user.id, **body.model_dump())
    session.add(scan)
    session.flush()
    session.add(AuditEvent(user_id=user.id, scan_id=scan.id, action="scan_started",
                           detail=body.model_dump()))
    session.commit()
    enqueue(session, scan, "start", on_failure=Status.FAILED)
    return ScanSummary.model_validate(scan)


@app.get("/scans")
def list_scans(
    user: CurrentUser, session: Db, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[ScanSummary]:
    query = select(Scan).order_by(Scan.created_at.desc()).limit(limit)
    if user.role != Role.REVIEWER:
        query = query.where(Scan.owner_id == user.id)
    return [ScanSummary.model_validate(scan) for scan in session.scalars(query)]


@app.get("/scans/{scan_id}")
def read_scan(scan_id: uuid.UUID, user: CurrentUser, session: Db) -> ScanDetail:
    return ScanDetail.model_validate(find_scan(session, scan_id, user))


@app.post("/scans/{scan_id}/decision", status_code=status.HTTP_202_ACCEPTED)
def decide(scan_id: uuid.UUID, body: Decision, user: Reviewer, session: Db) -> ScanSummary:
    scan = find_scan(session, scan_id, user)
    # One statement checks and changes the status, so only one of two decisions can win.
    changed = session.execute(
        update(Scan).where(Scan.id == scan_id, Scan.status == Status.WAITING)
        .values(status=Status.QUEUED, error=None)
    )
    if changed.rowcount != 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "This scan is not waiting for a decision")
    action = "approve" if body.approved else "reject"
    session.add(AuditEvent(user_id=user.id, scan_id=scan_id, action=f"fix_{action}",
                           detail={"reason": body.reason}))
    session.commit()
    session.refresh(scan)
    enqueue(session, scan, action, on_failure=Status.WAITING)
    return ScanSummary.model_validate(scan)
