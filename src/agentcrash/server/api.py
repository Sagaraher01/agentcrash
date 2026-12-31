"""The HTTP API."""

import logging
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from agentcrash.bots import BOTS
from agentcrash.server import bots, live, queue, reviews, saved, spans
from agentcrash.server.access import find_scan
from agentcrash.server.config import get_settings
from agentcrash.server.db import get_session
from agentcrash.server.models import ACTIVE, AuditEvent, Role, Scan, SignInFailure, Status, User
from agentcrash.server.security import authenticate, create_token, current_user, reviewer

MAX_SIGN_IN_FAILURES = 5
log = logging.getLogger(__name__)
app = FastAPI(title="AgentCrash", version="0.1.0")
Db = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]
Reviewer = Annotated[User, Depends(reviewer)]


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


class Me(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    username: str
    role: Role


class NewScan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bot: Literal[tuple(BOTS)] = "good"  # type: ignore[valid-type]
    own_bot_id: int | None = Field(None, description="Test this bot instead of `bot`")
    size: int = Field(6, ge=0, le=10, description="How many attacks to write")
    repeats: int = Field(2, ge=1, le=3, description="How often to run each case")
    turns: int = Field(1, ge=1, le=4, description="Most customer messages in one attack")
    saved: bool = Field(False, description="Also run the saved test cases")


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt: int = Field(ge=1, description="The fix that you read, from report.attempt")
    approved: bool
    reason: str = Field(min_length=5, max_length=500)


class Score(BaseModel):
    failed: int
    total: int


class ScanSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bot: str
    own_bot_id: int | None
    size: int
    repeats: int
    turns: int
    saved: bool
    status: Status
    error: str | None
    created_at: datetime
    updated_at: datetime
    before: Score | None = Field(description="First test")
    after: Score | None = Field(description="Test with the latest fix")


class ScanDetail(ScanSummary):
    report: dict


def enqueue(
    session: Session, scan: Scan, action: str, on_failure: Status, attempt: int = 0
) -> None:
    """Send after the commit, so the worker never gets an ID it cannot find."""
    try:
        queue.send(scan.id, action, attempt)
    except (BotoCoreError, ClientError) as error:
        log.exception("could not queue scan %s", scan.id)
        scan.status, scan.error = on_failure, "The scan could not be queued"
        session.commit()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The queue is not available, try again"
        ) from error


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    # Browsers must ask before they reuse a file, so an update never mixes old and new scripts.
    response.headers.setdefault("Cache-Control", "no-cache")
    if request.url.path not in ("/docs", "/docs/oauth2-redirect"):  # These load outside scripts.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
    return response


@app.get("/health")
def health(session: Db) -> dict:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


def caller_address(request: Request) -> str:
    if header := get_settings().client_address_header:
        return request.headers.get(header, "unknown")
    return request.client.host if request.client else "unknown"


@app.post("/auth/token")
def sign_in(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], request: Request, session: Db
) -> Token:
    # Count per name and address: a stranger elsewhere cannot lock the real user out.
    address = caller_address(request)
    who = f"{form.username.lower()[:50]}|{address}"[:120]
    mine = SignInFailure.who == who
    recent = SignInFailure.created_at > func.now() - timedelta(minutes=15)
    failures = session.scalar(select(func.count()).select_from(SignInFailure).where(mine, recent))
    if failures >= MAX_SIGN_IN_FAILURES:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong passwords. Wait 15 minutes",
            {"Retry-After": "900"},
        )
    user = authenticate(session, form.username, form.password)
    if user is None:
        session.add(SignInFailure(who=who))
        session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password")
    session.execute(delete(SignInFailure).where(mine))
    session.commit()
    return Token(access_token=create_token(user))


@app.get("/me")
def read_me(user: CurrentUser) -> Me:
    return Me.model_validate(user)


@app.post("/scans", status_code=status.HTTP_202_ACCEPTED)
def start_scan(body: NewScan, user: CurrentUser, session: Db) -> ScanSummary:
    values = body.model_dump()
    if body.own_bot_id is not None:
        values["bot"] = bots.find_bot(session, body.own_bot_id).name
        if body.size == 0 or body.saved:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "The saved cases belong to the refund bot. Write new attacks")
    if body.size == 0 and not (body.saved and saved.active_cases(session)):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Write at least one attack or run saved cases")
    # Lock the user's row, so two requests at once cannot both pass the limit.
    session.execute(select(User.id).where(User.id == user.id).with_for_update())
    active = session.scalar(
        select(func.count()).where(Scan.owner_id == user.id, Scan.status.in_(ACTIVE))
    )
    if active >= get_settings().max_active_scans:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Wait until one of your scans is finished"
        )
    scan = Scan(owner_id=user.id, **values)
    session.add(scan)
    session.flush()
    session.add(AuditEvent(user_id=user.id, scan_id=scan.id, action="scan_started",
                           detail=values))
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
        update(Scan).where(
            Scan.id == scan_id, Scan.status == Status.WAITING,
            # A page that still shows an older fix must not decide on a newer one.
            Scan.report["attempt"].as_integer() == body.attempt,
        )
        .values(status=Status.QUEUED, error=None)
    )
    if changed.rowcount != 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This fix is not waiting for a decision. Reload the page"
        )
    action = "approve" if body.approved else "reject"
    session.add(AuditEvent(user_id=user.id, scan_id=scan_id, action=f"fix_{action}",
                           detail={"reason": body.reason, "attempt": body.attempt}))
    session.commit()
    session.refresh(scan)
    enqueue(session, scan, action, on_failure=Status.WAITING, attempt=body.attempt)
    return ScanSummary.model_validate(scan)


app.include_router(reviews.router)
app.include_router(saved.router)
app.include_router(bots.router)
app.include_router(live.router)
app.include_router(spans.router)
# Last, so that it does not hide the API paths above.
app.mount("/", StaticFiles(directory=Path(__file__).parents[3] / "web", html=True), name="web")
