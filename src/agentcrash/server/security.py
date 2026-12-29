"""Passwords, tokens and the current user."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from agentcrash.server.config import get_settings
from agentcrash.server.db import get_session
from agentcrash.server.models import Role, User

ALGORITHM = "HS256"
hasher = PasswordHasher()
UNKNOWN_USER_HASH = hasher.hash("no such user")
bearer = OAuth2PasswordBearer(tokenUrl="auth/token")


def authenticate(session: Session, username: str, password: str) -> User | None:
    user = session.scalar(select(User).where(User.username == username))
    # Check a hash even for an unknown name, so timing does not reveal which names exist.
    try:
        hasher.verify(user.password_hash if user else UNKNOWN_USER_HASH, password)
    except (VerificationError, InvalidHashError):
        return None
    return user


def create_token(user: User) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    claims = {"sub": str(user.id), "iat": now,
              "exp": now + timedelta(minutes=settings.jwt_minutes)}
    return jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)


def current_user(
    token: Annotated[str, Depends(bearer)], session: Annotated[Session, Depends(get_session)]
) -> User:
    denied = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Sign in again", {"WWW-Authenticate": "Bearer"}
    )
    try:
        claims = jwt.decode(
            token, get_settings().jwt_secret, algorithms=[ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
        user = session.get(User, uuid.UUID(claims["sub"]))
    except (jwt.InvalidTokenError, ValueError) as error:
        raise denied from error
    if user is None:
        raise denied
    return user


def reviewer(user: Annotated[User, Depends(current_user)]) -> User:
    # The role is read from the database each time, so removing it works at once.
    if user.role != Role.REVIEWER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a reviewer can decide on a fix")
    return user
