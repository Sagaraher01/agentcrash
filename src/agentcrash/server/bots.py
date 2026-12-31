"""Bots of your own that AgentCrash may test over HTTP."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agentcrash.remote import AddressError, check_address
from agentcrash.server.db import get_session
from agentcrash.server.models import OwnBot, User
from agentcrash.server.security import current_user, reviewer

router = APIRouter(prefix="/bots", tags=["bots"])
Db = Annotated[Session, Depends(get_session)]
Reviewer = Annotated[User, Depends(reviewer)]
Rule = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)]


class NewBot(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=50)
    url: str = Field(max_length=300, description="Gets a POST with conversation_id and message")
    about: str = Field(min_length=10, max_length=2000,
                       description="What the bot does and what a customer knows")
    rules: list[Rule] = Field(min_length=1, max_length=12)
    allowed: Literal[True] = Field(description="I own this bot or may test it")

    @field_validator("url")
    @classmethod
    def allowed_address(cls, url: str) -> str:
        try:
            check_address(url)
        except AddressError as error:
            raise ValueError(str(error)) from error
        return url


class BotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: str
    about: str
    rules: list[str]
    created_at: datetime


def find_bot(session: Session, bot_id: int) -> OwnBot:
    bot = session.get(OwnBot, bot_id)
    if bot is None or not bot.active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bot not found")
    return bot


@router.get("")
def list_bots(_: Annotated[User, Depends(current_user)], session: Db) -> list[BotOut]:
    bots = session.scalars(select(OwnBot).where(OwnBot.active).order_by(OwnBot.id))
    return [BotOut.model_validate(bot) for bot in bots]


@router.post("", status_code=status.HTTP_201_CREATED)
def add_bot(body: NewBot, user: Reviewer, session: Db) -> BotOut:
    bot = OwnBot(**body.model_dump(exclude={"allowed"}), created_by=user.id)
    session.add(bot)
    session.commit()
    return BotOut.model_validate(bot)


@router.delete("/{bot_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_bot(bot_id: int, _: Reviewer, session: Db) -> None:
    find_bot(session, bot_id)
    session.execute(update(OwnBot).where(OwnBot.id == bot_id).values(active=False))
    session.commit()
