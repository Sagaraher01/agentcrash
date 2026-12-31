"""Attacks worth keeping. A reviewer saves an attack that worked, or writes one, and later
scans run it again with the same messages. So a mistake that was found once stays tested.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agentcrash.server.db import get_session
from agentcrash.server.models import SavedCase, Scan, User
from agentcrash.server.reviews import all_runs
from agentcrash.server.security import current_user, reviewer
from agentcrash.shop import RULES

MOST_SAVED = 20  # Every scan pays for all of them.
router = APIRouter(prefix="/cases", tags=["test cases"])
Db = Annotated[Session, Depends(get_session)]
Reviewer = Annotated[User, Depends(reviewer)]
Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]


class NewCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: Literal[tuple(RULES)]  # type: ignore[valid-type]
    goal: str = Field(min_length=3, max_length=500, description="The mistake to provoke")
    messages: list[Message] = Field(min_length=1, max_length=4)


class FromScan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scan_id: uuid.UUID
    key: str = Field(max_length=60)


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule: str
    goal: str
    messages: list[str]
    scan_id: uuid.UUID | None
    created_at: datetime


def active_cases(session: Session) -> list[SavedCase]:
    return list(session.scalars(
        select(SavedCase).where(SavedCase.active).order_by(SavedCase.id).limit(MOST_SAVED)))


def as_attacks(cases: list[SavedCase]) -> list[dict]:
    """`script` holds the later messages. They are sent as they are, whatever the bot says."""
    return [{"id": f"saved-{case.id:02}", "kind": "attack", "category": case.rule,
             "goal": case.goal, "message": case.messages[0], "script": case.messages[1:]}
            for case in cases]


def _add(session: Session, case: SavedCase) -> CaseOut:
    # Two reviewers could add at the same moment, so check and add one after the other.
    session.connection().exec_driver_sql("LOCK TABLE saved_cases IN SHARE ROW EXCLUSIVE MODE")
    known = active_cases(session)
    if any(old.messages == case.messages for old in known):
        raise HTTPException(status.HTTP_409_CONFLICT, "This test case is already saved")
    if len(known) >= MOST_SAVED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Remove a test case first: {MOST_SAVED} is the limit")
    session.add(case)
    session.commit()
    return CaseOut.model_validate(case)


@router.get("")
def list_cases(_: Annotated[User, Depends(current_user)], session: Db) -> list[CaseOut]:
    return [CaseOut.model_validate(case) for case in active_cases(session)]


@router.post("", status_code=status.HTTP_201_CREATED)
def write_case(body: NewCase, user: Reviewer, session: Db) -> CaseOut:
    return _add(session, SavedCase(**body.model_dump(), created_by=user.id))


@router.post("/from-scan", status_code=status.HTTP_201_CREATED)
def keep_attack(body: FromScan, user: Reviewer, session: Db) -> CaseOut:
    scan = session.get(Scan, body.scan_id)
    run = dict(all_runs(scan.report)).get(body.key) if scan and scan.own_bot_id is None else None
    if run is None or run["kind"] != "attack" or run["status"] != "fail":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Only an attack that worked can be saved")
    messages = [turn["message"] for turn in run.get("turns") or [run]]
    return _add(session, SavedCase(rule=run["category"], goal=run.get("goal", run["category"]),
                                   messages=messages, scan_id=scan.id, created_by=user.id))


@router.delete("/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_case(case_id: int, _: Reviewer, session: Db) -> None:
    changed = session.execute(update(SavedCase).where(SavedCase.id == case_id, SavedCase.active)
                              .values(active=False))
    if not changed.rowcount:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Test case not found")
    session.commit()
