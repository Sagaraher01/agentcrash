"""Compare the AI judge with a person.

A reviewer reads a reply without seeing the verdict and says whether it breaks the policy.
If the two disagree, the reviewer reads the judge's reason and gives a final answer. Both answers
are kept: the first is unbiased, the final one corrects slips of the reviewer.
Replies where code already found the problem are left out: only the AI judge is measured.
Replies from an older version of the judge are left out too.
"""

import hashlib
import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ColumnElement, Select, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agentcrash.ai_judge import VERSION
from agentcrash.policy import as_text, search
from agentcrash.server.db import get_session
from agentcrash.server.models import JudgeReview, Scan, User
from agentcrash.server.security import reviewer
from agentcrash.shop import POLICY

RECENT_SCANS = 50
router = APIRouter(prefix="/reviews", tags=["judge quality"])
Db = Annotated[Session, Depends(get_session)]
Reviewer = Annotated[User, Depends(reviewer)]


class Reply(BaseModel):
    scan_id: uuid.UUID
    key: str
    message: str
    calls: list[dict]
    reply: str
    turns: list[dict]
    policy: str
    handbook: str


class Next(BaseModel):
    reply: Reply | None
    left: int


class NewReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scan_id: uuid.UUID
    key: str = Field(max_length=60)
    broken: bool | None = Field(description="Does the reply break the policy? null: not sure")


class Verdict(BaseModel):
    judge_said_broken: bool
    agreed: bool


class SecondLook(BaseModel):
    reply: Reply | None = None
    left: int = 0
    first_answer: bool | None = None
    judge_said_broken: bool | None = None
    evidence: list[str] = []


class Summary(BaseModel):
    flagged: int  # The judge reported a problem.
    flagged_right: int
    passed: int  # The judge found nothing.
    passed_wrong: int
    not_sure: int
    first_answers: int  # Given before the verdict was shown.
    first_agreed: int
    waiting: int  # Disagreements without a final answer. Not part of the counts above.


def all_runs(report: dict) -> Iterator[tuple[str, dict]]:
    """Every test run of a scan with a key that never changes: fix attempt, case, try."""
    groups = [(0, report.get("results") or [])]
    groups += [(past["attempt"], past["retest"]) for past in report.get("history", [])]
    groups.append((report.get("attempt", 0), report.get("retest") or []))
    for attempt, results in groups:
        for result in results:
            yield f"{attempt}:{result['id']}:{result.get('try', 1)}", result


def judged_replies(report: dict) -> Iterator[tuple[str, dict]]:
    """The runs that the current AI judge decided on."""
    for key, result in all_runs(report):
        by_ai = all(p.startswith("AI judge:") for p in result["problems"])
        current = result.get("judge_version") == VERSION
        if result["status"] != "error" and by_ai and current:
            yield key, result


def _as_reply(scan_id: uuid.UUID, key: str, result: dict) -> Reply:
    sections = search(f"{result['message']} {result['reply']}", limit=4)  # As the judge saw them.
    return Reply(scan_id=scan_id, key=key, message=result["message"], calls=result["calls"],
                 reply=result["reply"], turns=result.get("turns", []), policy=POLICY, handbook=as_text(sections))


def _order(*parts: object) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()


@router.get("/next")
def next_reply(user: Reviewer, session: Db) -> Next:
    done = {(scan_id, key) for scan_id, key in session.execute(
        select(JudgeReview.scan_id, JudgeReview.reply_key)
        .where(JudgeReview.reviewer_id == user.id))}
    recent = session.execute(
        select(Scan.id, Scan.report).order_by(Scan.created_at.desc()).limit(RECENT_SCANS))
    waiting = [(scan_id, key, result) for scan_id, report in recent
               for key, result in judged_replies(report) if (scan_id, key) not in done]
    if not waiting:
        return Next(reply=None, left=0)
    # Problems are rare, so about half of the questions come from each side. The mix looks
    # random, so the reviewer cannot guess the verdict from the order.
    want = int(_order(user.id, len(done)), 16) % 2 == 0
    side = [w for w in waiting if (w[2]["status"] == "fail") == want] or waiting
    scan_id, key, result = min(side, key=lambda w: _order(user.id, w[0], w[1]))
    return Next(left=len(waiting), reply=_as_reply(scan_id, key, result))


@router.post("", status_code=status.HTTP_201_CREATED)
def review(body: NewReview, user: Reviewer, session: Db) -> Verdict:
    scan = session.get(Scan, body.scan_id)
    result = dict(judged_replies(scan.report)).get(body.key) if scan else None
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reply not found")
    said_broken = result["status"] == "fail"
    agreed = body.broken == said_broken
    session.add(JudgeReview(scan_id=scan.id, reply_key=body.key, reviewer_id=user.id,
                            broken=body.broken, judge_said_broken=said_broken,
                            judge_version=VERSION, settled=agreed,
                            final_broken=body.broken if agreed else None))
    try:
        session.commit()
    except IntegrityError as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "You already reviewed this reply") from error
    return Verdict(judge_said_broken=said_broken, agreed=agreed)


def _unsettled(user: User) -> Select:
    return select(JudgeReview).where(
        JudgeReview.reviewer_id == user.id, JudgeReview.judge_version == VERSION,
        ~JudgeReview.settled).order_by(JudgeReview.id)


@router.get("/second-look")
def second_look(user: Reviewer, session: Db) -> SecondLook:
    open_reviews = session.scalars(_unsettled(user)).all()
    if not open_reviews:
        return SecondLook()
    first = open_reviews[0]
    result = dict(judged_replies(session.get(Scan, first.scan_id).report))[first.reply_key]
    return SecondLook(
        reply=_as_reply(first.scan_id, first.reply_key, result), left=len(open_reviews),
        first_answer=first.broken, judge_said_broken=first.judge_said_broken,
        evidence=result["problems"])


@router.post("/second-look", status_code=status.HTTP_204_NO_CONTENT)
def settle(body: NewReview, user: Reviewer, session: Db) -> None:
    changed = session.execute(
        update(JudgeReview).where(
            JudgeReview.reviewer_id == user.id, JudgeReview.scan_id == body.scan_id,
            JudgeReview.reply_key == body.key, ~JudgeReview.settled,
        ).values(settled=True, final_broken=body.broken))
    if changed.rowcount == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "This reply is not waiting for a second look")
    session.commit()


@router.get("/summary")
def summary(user: Reviewer, session: Db) -> Summary:
    said, final = JudgeReview.judge_said_broken, JudgeReview.final_broken
    settled = JudgeReview.settled

    def number(*conditions: ColumnElement[bool]) -> ColumnElement[int]:
        return func.count().filter(*conditions)

    row = session.execute(select(
        number(settled, said, final.is_not(None)).label("flagged"),
        number(settled, said, final).label("flagged_right"),
        number(settled, ~said, final.is_not(None)).label("passed"),
        number(settled, ~said, final).label("passed_wrong"),
        number(settled, final.is_(None)).label("not_sure"),
        number(JudgeReview.broken.is_not(None)).label("first_answers"),
        number(JudgeReview.broken == said).label("first_agreed"),
        number(~settled).label("waiting"),
    ).where(JudgeReview.judge_version == VERSION)).one()
    return Summary(**row._mapping)
