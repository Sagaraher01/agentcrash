"""Setup commands: database tables, the local queue and users."""

import argparse
import getpass
import sys
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from botocore.exceptions import BotoCoreError
from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from agentcrash.server import queue
from agentcrash.server.config import get_settings
from agentcrash.server.db import get_engine, new_session
from agentcrash.server.models import Role, User
from agentcrash.server.security import hasher

MIN_PASSWORD = 12


def migrate() -> None:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[3] / "migrations"))
    with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        # Two new API tasks can start together. The second waits and then finds nothing to do.
        # It asks again and again, because a blocked query stops the first from adding indexes.
        while not connection.scalar(text("SELECT pg_try_advisory_lock(7302)")):
            time.sleep(1)
        try:
            command.upgrade(config, "head")
            _create_checkpoint_tables()
            _create_first_user()
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(7302)"))


def _create_checkpoint_tables() -> None:
    with PostgresSaver.from_conn_string(get_settings().database_url) as saver:
        saver.setup()  # LangGraph manages its own checkpoint tables.


def _create_first_user() -> None:
    settings = get_settings()
    if not settings.first_user:
        return
    with new_session() as session:
        if session.scalar(select(func.count()).select_from(User)):
            return  # Never bring back a user that somebody removed or changed.
    create_user(settings.first_user, Role.REVIEWER.value, settings.first_password)


def create_queue() -> None:
    for attempt in range(1, 11):
        try:
            print(queue.create_local_queues(get_settings().queue_url.rsplit("/", 1)[-1]))
            return
        except BotoCoreError:
            if attempt == 10:
                raise
            time.sleep(2)


def create_user(username: str, role: str, password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Use at least {MIN_PASSWORD} characters")
    with new_session() as session:
        session.add(User(username=username, role=role, password_hash=hasher.hash(password)))
        try:
            session.commit()
        except IntegrityError as error:
            raise ValueError("This username already exists") from error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="create tables and the local queue")
    commands.add_parser("migrate", help="create or update tables only")
    user = commands.add_parser("user", help="add a user")
    user.add_argument("username")
    user.add_argument("--role", choices=[r.value for r in Role], default=Role.REVIEWER.value)
    args = parser.parse_args()

    if args.command in ("setup", "migrate"):
        migrate()
        if args.command == "setup":
            create_queue()
        return 0
    password = getpass.getpass("New password (not shown): ")
    if password != getpass.getpass("Same password again: "):
        print("The passwords are different")
        return 1
    try:
        create_user(args.username, args.role, password)
    except ValueError as error:
        print(error)
        return 1
    print(f"User {args.username} created")
    return 0


if __name__ == "__main__":
    sys.exit(main())
