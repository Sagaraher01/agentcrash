"""Take scans from the queue and run them.

SQS can deliver a message twice, and a worker can stop at any moment. Both are
safe: a database lock allows one worker per scan, and the saved workflow state
decides what is left to do.
"""

import json
import logging
import multiprocessing
import signal
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from sqlalchemy import text

from agentcrash.bots import BOTS
from agentcrash.cases import load_cases
from agentcrash.llm import ModelError
from agentcrash.server import live, queue
from agentcrash.server.config import get_settings
from agentcrash.server.db import get_engine, new_session
from agentcrash.server.models import OwnBot, Scan, Status
from agentcrash.server.saved import active_cases, as_attacks
from agentcrash.server.spans import scan_span, start_tracing
from agentcrash.target import TargetError
from agentcrash.workflow import build_workflow, report

log = logging.getLogger("agentcrash.worker")


@contextmanager
def scan_lock(scan_id: uuid.UUID) -> Iterator[bool]:
    """A lock that PostgreSQL releases by itself if this worker dies."""
    with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        key = {"key": scan_id.int % 2**63}
        locked = connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), key)
        try:
            yield bool(locked)
        finally:
            if locked:
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), key)


@contextmanager
def keep_message(message: dict, every: int = 60) -> Iterator[None]:
    """Tell SQS that we are still working, so it does not give the scan to another worker."""
    stop = threading.Event()

    def beat() -> None:
        while not stop.wait(every):
            try:
                queue.extend(message)
            except Exception:
                log.exception("could not extend the message")

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()


def save(scan_id: uuid.UUID, **changes) -> None:
    with new_session() as session:
        scan = session.get(Scan, scan_id)
        for name, value in changes.items():
            setattr(scan, name, value)
        session.commit()


def own_bot_input(scan: Scan) -> dict:
    settings = get_settings()
    with new_session() as session:
        bot = session.get(OwnBot, scan.own_bot_id)
    rules = {f"Rule {number}": rule for number, rule in enumerate(bot.rules, 1)}
    return {"remote": {"url": bot.url, "rules": rules, "about": bot.about},
            "size": scan.size, "repeats": scan.repeats, "turns": scan.turns, "normal_cases": [],
            "bot_model": "", "helper_model": settings.helper_model}


def next_input(
    scan: Scan, action: str, attempt: int, snapshot
) -> tuple[bool, dict | Command | None]:
    """Decide from the saved state what is left: (is there work, input for the workflow)."""
    if not snapshot.values and scan.own_bot_id is not None:
        return True, own_bot_input(scan)
    if not snapshot.values:
        settings = get_settings()
        with new_session() as session:
            saved_cases = as_attacks(active_cases(session)) if scan.saved else []
        cases = [c for c in load_cases(settings.case_file) if c["kind"] == "normal"]
        return True, {"prompt": BOTS[scan.bot].prompt,
                      "guarded": BOTS[scan.bot].guarded, "size": scan.size, "repeats": scan.repeats,
                      "turns": scan.turns, "saved_cases": saved_cases,
                      "normal_cases": cases, "bot_model": settings.bot_model,
                      "helper_model": settings.helper_model}
    if snapshot.interrupts:
        # A repeated message, or one about an earlier fix, must not decide anything.
        if action in ("approve", "reject") and attempt == snapshot.values["attempt"]:
            return True, Command(resume=action == "approve")
        return False, None
    return bool(snapshot.next), None  # Continue after a crash, or nothing left.


def read_report(workflow, config: dict) -> dict:
    return report(workflow.get_state(config).values)


def run_scan(scan_id: uuid.UUID, action: str, attempt: int) -> None:
    with new_session() as session:
        scan = session.get(Scan, scan_id)
    if scan is None:
        log.warning("scan %s does not exist", scan_id)
        return
    with PostgresSaver.from_conn_string(get_settings().database_url) as saver:
        workflow = build_workflow(saver)
        config = {"configurable": {"thread_id": str(scan_id)}}
        work, value = next_input(scan, action, attempt, workflow.get_state(config))
        if work:
            save(scan_id, status=Status.RUNNING, error=None)
            with scan_span(scan_id, action):
                for step in workflow.stream(value, config, stream_mode="updates"):
                    log.info("scan %s finished %s", scan_id, ", ".join(step))
                    save(scan_id, report=read_report(workflow, config))  # Shows progress.
        snapshot = workflow.get_state(config)
        save(scan_id, error=None,
             status=Status.WAITING if snapshot.interrupts else Status.FINISHED,
             report=read_report(workflow, config))


def handle(message: dict) -> None:
    body = json.loads(message["Body"])
    scan_id, action = uuid.UUID(body["scan_id"]), body["action"]
    tries = int(message["Attributes"]["ApproximateReceiveCount"])
    with scan_lock(scan_id) as locked:
        if not locked:
            log.info("scan %s is running in another worker", scan_id)
            return  # Not deleted: SQS offers it again later.
        try:
            with keep_message(message):
                run_scan(scan_id, action, body.get("attempt", 0))
        except Exception as error:
            log.exception("scan %s failed on try %s", scan_id, tries)
            last = tries >= get_settings().max_deliveries
            # Show our own errors; keep the text of unexpected ones in the log only.
            known = isinstance(error, (ModelError, TargetError))
            save(scan_id, status=Status.FAILED if last else Status.QUEUED,
                 error=str(error)[:500] if known else "Unexpected error, see the worker log")
            if not last:
                queue.extend(message, 30 * tries)
            return  # After the last try SQS moves the message to the dead-letter queue.
        queue.delete(message)


def start_live_test() -> multiprocessing.Process:
    """Live chats run in a process of their own, which ends together with this one."""
    process = multiprocessing.get_context("spawn").Process(
        target=live.main, name="live-test", daemon=True)
    process.start()
    return process


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    tracing = start_tracing()
    stopping = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stopping.set())
    live_test = start_live_test()
    log.info("worker started")
    while not stopping.is_set():
        try:
            if not live_test.is_alive():
                log.error("the live test process ended, starting it again")
                live_test = start_live_test()
            message = queue.receive()
            if message:
                handle(message)
        except Exception:
            log.exception("worker loop error")
            stopping.wait(5)
    tracing.shutdown()  # Saves the last spans.
    log.info("worker stopped")


if __name__ == "__main__":
    main()
