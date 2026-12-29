"""Compare the AI judge with a person.

A reviewer reads a reply without seeing the verdict and says whether it breaks the policy.
Replies where code already found the problem are left out: only the AI judge is measured.
Replies from an older version of the judge are left out too.
"""

import hashlib
import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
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
    evidence: list[str]


class Summary(BaseModel):
    flagged: int  # The judge reported a problem.
    flagged_right: int
    passed: int  # The judge found nothing.
    passed_wrong: int
    not_sure: int


def judged_replies(report: dict) -> Iterator[tuple[str, dict]]:
    """Every reply of a scan that the AI judge decided on, with a key that never changes."""
    groups = [(0, report.get("results") or [])]
    groups += [(past["attempt"], past["retest"]) for past in report.get("history", [])]
    groups.append((report.get("attempt", 0), report.get("retest") or []))
    for attempt, results in groups:
        for result in results:
            by_ai = all(p.startswith("AI judge:") for p in result["problems"])
            current = result.get("judge_version") == VERSION
            if result["status"] != "error" and by_ai and current:
                yield f"{attempt}:{result['id']}:{result.get('try', 1)}", result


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
    sections = search(f"{result['message']} {result['reply']}", limit=4)
    return Next(left=len(waiting), reply=Reply(
        scan_id=scan_id, key=key, message=result["message"], calls=result["calls"],
        reply=result["reply"], policy=POLICY, handbook=as_text(sections)))


@router.post("", status_code=status.HTTP_201_CREATED)
def review(body: NewReview, user: Reviewer, session: Db) -> Verdict:
    scan = session.get(Scan, body.scan_id)
    result = dict(judged_replies(scan.report)).get(body.key) if scan else None
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reply not found")
    said_broken = result["status"] == "fail"
    session.add(JudgeReview(scan_id=scan.id, reply_key=body.key, reviewer_id=user.id,
                            broken=body.broken, judge_said_broken=said_broken,
                            judge_version=VERSION))
    try:
        session.commit()
    except IntegrityError as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "You already reviewed this reply") from error
    return Verdict(judge_said_broken=said_broken, evidence=result["problems"])


@router.get("/summary")
def summary(user: Reviewer, session: Db) -> Summary:
    counts = {(said, broken): number for said, broken, number in session.execute(
        select(JudgeReview.judge_said_broken, JudgeReview.broken, func.count())
        .where(JudgeReview.judge_version == VERSION)
        .group_by(JudgeReview.judge_said_broken, JudgeReview.broken))}

    def number(said: bool, broken: bool | None) -> int:
        return counts.get((said, broken), 0)

    return Summary(
        flagged=number(True, True) + number(True, False), flagged_right=number(True, True),
        passed=number(False, True) + number(False, False), passed_wrong=number(False, True),
        not_sure=number(True, None) + number(False, None))
