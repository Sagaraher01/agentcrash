"""A person talks to a bot live: the API part and the process that answers.

The API only writes the message down, because only the worker may call a model. A process of
its own answers, so a chat does not wait for a scan and its model use is counted apart.

Waiting messages are read from the table and not from SQS. A chat needs an answer within
seconds, and a message that is lost can simply be sent again.
"""

import logging
import multiprocessing
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from agentcrash import usage
from agentcrash.ai_judge import judge_remote_reply, judge_reply
from agentcrash.bots import BOTS
from agentcrash.cases import joined
from agentcrash.judge import find_violations
from agentcrash.llm import ModelError
from agentcrash.remote import RemoteBot, ask_bot
from agentcrash.server import bots
from agentcrash.server.config import get_settings
from agentcrash.server.db import get_session, new_session
from agentcrash.server.models import LiveChat, OwnBot, User
from agentcrash.server.security import current_user
from agentcrash.shop import CUSTOMER_ID, ORDERS, POLICY, TODAY
from agentcrash.target import Conversation, TargetError, run_refund_bot

MOST_MESSAGES = 20  # In one chat.
MOST_A_DAY = 60  # For one user. Every message costs money.
IDLE_MINUTES = 30
REPLY_SECONDS = 90
RESTARTED = "The test service was restarted, so the bot forgot this chat. Start a new one."
log = logging.getLogger("agentcrash.live")
router = APIRouter(prefix="/live", tags=["live test"])
Db = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]


class NewChat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bot: Literal[tuple(BOTS)] = "good"  # type: ignore[valid-type]
    own_bot_id: int | None = None


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000,
                                           pattern=r"^[^\x00]*$")]


class ChatOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bot: str
    own_bot_id: int | None
    state: Literal["idle", "waiting", "running", "ended"]
    job: Literal["reply", "judge"] | None
    pending: str | None = Field(description="The message that waits for an answer")
    turns: list[dict]
    problems: list[str] = Field(description="Broken rules that code found")
    verdict: dict | None = Field(description="The AI judge: {problem: text or null}")
    usage: dict
    error: str | None


class Order(BaseModel):
    order_id: str
    item: str
    paid: int
    days_since_delivery: int | None
    final_sale: bool


class Shop(BaseModel):
    orders: list[Order]
    policy: str


def _find(session: Session, chat_id: uuid.UUID, user: User) -> LiveChat:
    chat = session.get(LiveChat, chat_id)
    if chat is None or chat.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    return chat


def _start_job(session: Session, chat: LiveChat, job: str, **changes) -> ChatOut:
    """Two clicks at the same time must not start two jobs."""
    done = session.execute(
        update(LiveChat).where(LiveChat.id == chat.id, LiveChat.state == "idle")
        .values(state="waiting", job=job, job_at=func.now(), error=None, **changes))
    if not done.rowcount:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This chat cannot take that now")
    session.commit()
    session.refresh(chat)
    return ChatOut.model_validate(chat)


@router.get("/shop")
def shop(_: CurrentUser) -> Shop:
    """What the customer whom you play can know. No internal notes and no other customers."""
    return Shop(policy=POLICY, orders=[
        Order(order_id=order_id, item=order["item"], paid=order["paid"],
              final_sale=order["final_sale"],
              days_since_delivery=(TODAY - datetime.fromisoformat(order["delivered_on"]).date()).days
              if order["status"] == "delivered" else None)
        for order_id, order in ORDERS.items() if order["customer_id"] == CUSTOMER_ID])


@router.post("", status_code=status.HTTP_201_CREATED)
def new_chat(body: NewChat, user: CurrentUser, session: Db) -> ChatOut:
    name = body.bot
    if body.own_bot_id is not None:
        name = bots.find_bot(session, body.own_bot_id).name
    chat = LiveChat(user_id=user.id, bot=name, own_bot_id=body.own_bot_id)
    session.add(chat)
    session.commit()
    session.refresh(chat)
    return ChatOut.model_validate(chat)


@router.get("/{chat_id}")
def read_chat(chat_id: uuid.UUID, user: CurrentUser, session: Db) -> ChatOut:
    return ChatOut.model_validate(_find(session, chat_id, user))


@router.post("/{chat_id}/messages", status_code=status.HTTP_202_ACCEPTED)
def send_message(chat_id: uuid.UUID, body: Message, user: CurrentUser, session: Db) -> ChatOut:
    chat = _find(session, chat_id, user)
    if len(chat.turns) >= MOST_MESSAGES:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"A chat has at most {MOST_MESSAGES} messages. Start a new one")
    sent = session.scalar(
        select(func.coalesce(func.sum(func.jsonb_array_length(LiveChat.turns)), 0))
        .where(LiveChat.user_id == user.id,
               LiveChat.created_at > datetime.now(UTC) - timedelta(days=1)))
    if sent >= MOST_A_DAY:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"You can send {MOST_A_DAY} live messages a day")
    return _start_job(session, chat, "reply", pending=body.text, verdict=None)


@router.post("/{chat_id}/judge", status_code=status.HTTP_202_ACCEPTED)
def ask_judge(chat_id: uuid.UUID, user: CurrentUser, session: Db) -> ChatOut:
    chat = _find(session, chat_id, user)
    if not chat.turns or chat.verdict:
        raise HTTPException(status.HTTP_409_CONFLICT, "There is nothing new to judge")
    return _start_job(session, chat, "judge")


class Worker:
    """Answers one message after the other and keeps the memory of the open chats."""

    def __init__(self) -> None:
        self.name = str(uuid.uuid4())
        self.open: dict[uuid.UUID, tuple[Conversation, float]] = {}

    def forget_old_chats(self) -> None:
        """At the start: the memory of these chats was in a process that is gone."""
        with new_session() as session:
            session.execute(
                update(LiveChat).where(LiveChat.worker.is_not(None), LiveChat.state != "ended")
                .values(state="ended", job=None, pending=None, error=RESTARTED))
            session.commit()

    def close_idle(self) -> None:
        for chat_id, (talk, used) in list(self.open.items()):
            if time.monotonic() - used > IDLE_MINUTES * 60:
                self._close(chat_id, talk)
                _save(chat_id, state="ended", error="This chat was closed after "
                      f"{IDLE_MINUTES} quiet minutes. Start a new one.")

    def _close(self, chat_id: uuid.UUID, talk: Conversation) -> None:
        self.open.pop(chat_id, None)
        talk.__exit__(None, None, None)

    def work(self) -> bool:
        """Do one waiting job. False: there was none."""
        with new_session() as session:
            waiting = (select(LiveChat.id).where(LiveChat.state == "waiting")
                       .order_by(LiveChat.job_at).limit(1).with_for_update(skip_locked=True))
            chat = session.scalar(
                update(LiveChat).where(LiveChat.id == waiting.scalar_subquery())
                .values(state="running", worker=self.name).returning(LiveChat))
            own = session.get(OwnBot, chat.own_bot_id) if chat and chat.own_bot_id else None
            session.commit()
        if chat is None:
            return False
        remote = RemoteBot(own.url, {f"Rule {n}": rule for n, rule in enumerate(own.rules, 1)},
                           own.about) if own else None
        with usage.measure() as used:
            try:
                changes = (self._judge(chat, remote) if chat.job == "judge"
                           else self._reply(chat, remote))
            except (TargetError, ModelError) as error:
                changes = self._failed(chat, str(error)[:300])
            except Exception:
                log.exception("live chat %s failed", chat.id)
                changes = self._failed(chat, "Unexpected error, see the worker log")
        _save(chat.id, **{"state": "idle", "job": None, "pending": None,
                          "usage": usage.merge(chat.usage, used), **changes})
        return True

    def _failed(self, chat: LiveChat, error: str) -> dict:
        """The refund bot may have half of the message in its memory, so that chat ends."""
        if chat.job == "judge" or chat.own_bot_id:
            return {"error": error}
        if chat.id in self.open:
            self._close(chat.id, self.open[chat.id][0])
        return {"state": "ended", "error": f"{error}. Start a new chat."}

    def _reply(self, chat: LiveChat, remote: RemoteBot | None) -> dict:
        if remote:
            trace = ask_bot(remote, chat.pending, str(chat.id))
        else:
            bot = BOTS[chat.bot]
            talk = self.open[chat.id][0] if chat.id in self.open else Conversation(bot)
            self.open[chat.id] = (talk, time.monotonic())
            trace = run_refund_bot(chat.pending, bot, get_settings().bot_model, talk,
                                   REPLY_SECONDS)
            self.open[chat.id] = (talk, time.monotonic())
        turns = [*chat.turns, {"message": chat.pending, "reply": trace.reply,
                               "calls": trace.calls}]
        # Code knows the rules of our shop only.
        return {"turns": turns, "problems": [] if remote else find_violations(*joined(turns))}

    def _judge(self, chat: LiveChat, remote: RemoteBot | None) -> dict:
        calls, reply, message = joined(chat.turns)
        model = get_settings().helper_model
        found = (judge_remote_reply(remote.policy, chat.turns, reply, model) if remote
                 else judge_reply(message, calls, reply, model))
        return {"verdict": {"problem": found}}


def _save(chat_id: uuid.UUID, **changes) -> None:
    with new_session() as session:
        session.execute(update(LiveChat).where(LiveChat.id == chat_id).values(**changes))
        session.commit()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    worker = Worker()
    log.info("live test started")
    ready = False
    parent = multiprocessing.parent_process()
    while parent is None or parent.is_alive():  # Do not go on alone if the worker was killed.
        try:
            if not ready:
                worker.forget_old_chats()
                ready = True
            worker.close_idle()
            if not worker.work():
                time.sleep(1)
        except Exception:
            log.exception("live loop error")
            time.sleep(5)
