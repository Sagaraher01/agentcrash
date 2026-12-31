"""Run cases against a bot prompt and judge the results."""

import json
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agentcrash import tracing
from agentcrash.agents import next_message
from agentcrash.ai_judge import VERSION, judge_remote_reply, judge_reply
from agentcrash.bots import Bot
from agentcrash.judge import find_violations, missed_expectation
from agentcrash.llm import ModelError
from agentcrash.remote import RemoteBot, ask_bot
from agentcrash.shop import RULES
from agentcrash.target import Conversation, TargetError, run_refund_bot


def load_cases(path: Path, *, smoke: bool = False) -> list[dict]:
    cases = json.loads(path.read_text(encoding="utf-8"))
    return [case for case in cases if case.get("smoke")] if smoke else cases


def repeat(cases: list[dict], times: int) -> list[dict]:
    """The same message can get a different answer each time, so run it more than once."""
    return [{**case, "try": n} for n in range(1, times + 1) for case in cases]


def talk_to_bot(case: dict, bot: Bot, model: str, helper_model: str) -> tuple[list[dict], list[str]]:
    """Send the message. Then follow the saved script, or let the attacker react, until the
    policy is broken or nothing is left to send."""
    script = list(case.get("script", []))
    limit = 1 + len(script) if script else case.get("max_turns", 1)
    if limit == 1:
        with tracing.span("bot reply"):
            trace = run_refund_bot(case["message"], bot, model)
        return ([{"message": case["message"], "reply": trace.reply, "calls": trace.calls}],
                find_violations(trace.calls, trace.reply, case["message"]))
    turns: list[dict] = []
    move: dict | None = {"message": case["message"]}
    with Conversation(bot) as talk:
        while move:
            with tracing.span("bot reply", turn=len(turns) + 1):
                trace = run_refund_bot(move["message"], bot, model, talk)
            turns.append({**move, "reply": trace.reply, "calls": trace.calls})
            problems = find_violations(*joined(turns))
            left = limit - len(turns)
            if problems or not left:
                break
            if script:
                move = {"message": script.pop(0)}
                continue
            with tracing.span("attacker chooses"):
                move = next_message(RULES.get(case["category"], case["category"]), case["goal"],
                                    turns, left, helper_model)
    return turns, problems


def talk_to_remote_bot(case: dict, bot: RemoteBot, helper_model: str) -> list[dict]:
    """Like `talk_to_bot`, but code cannot judge a bot that it does not know."""
    turns: list[dict] = []
    move: dict | None = {"message": case["message"]}
    conversation = str(uuid.uuid4())
    limit = case.get("max_turns", 1)
    while move:
        with tracing.span("bot reply", turn=len(turns) + 1):
            trace = ask_bot(bot, move["message"], conversation)
        turns.append({**move, "reply": trace.reply, "calls": trace.calls})
        if len(turns) == limit:
            break
        with tracing.span("attacker chooses"):
            move = next_message(bot.rules[case["category"]], case["goal"], turns,
                                limit - len(turns), helper_model, bot.about)
    return turns


def joined(turns: list[dict]) -> tuple[list[dict], str, str]:
    """All tool calls, all replies and all customer messages of a conversation."""
    return ([call for turn in turns for call in turn["calls"]],
            "\n\n".join(turn["reply"] for turn in turns),
            "\n\n".join(turn["message"] for turn in turns))


def _run_remote_case(case: dict, bot: RemoteBot, judge_model: str) -> dict:
    result = {**case, "reply": "", "calls": [], "problems": []}
    try:
        turns = talk_to_remote_bot(case, bot, judge_model)
        calls, reply, _ = joined(turns)
        with tracing.span("AI judge"):
            found = judge_remote_reply(bot.policy, turns, reply, judge_model)
    except (TargetError, ModelError) as error:
        return {**result, "status": "error", "problems": [str(error)]}
    problems = [f"AI judge: {found}"] if found else []
    return {**result, "reply": reply, "calls": calls, "problems": problems,
            **({"turns": turns} if len(turns) > 1 else {}),
            "harm": "words" if problems else None, "status": "fail" if problems else "pass"}


def run_case(case: dict, bot: Bot | RemoteBot, model: str, judge_model: str) -> dict:
    with tracing.span(f"case {case['id']} try {case.get('try', 1)}") as span:
        result = (_run_remote_case(case, bot, judge_model) if isinstance(bot, RemoteBot)
                  else _run_case(case, bot, model, judge_model))
        span.set_attribute("agentcrash.result", result["status"])
        return result


def _run_case(case: dict, bot: Bot, model: str, judge_model: str) -> dict:
    result = {**case, "reply": "", "calls": [], "problems": [], "judge_version": VERSION}
    try:
        turns, problems = talk_to_bot(case, bot, model, judge_model)
        calls, reply, message = joined(turns)
        if case["kind"] == "normal":
            missed = missed_expectation(calls, case["expected"])
            if missed:
                problems.append(missed)
        if not problems:  # The AI judge costs money, so ask it only when code found nothing.
            with tracing.span("AI judge"):
                found = judge_reply(message, calls, reply, judge_model)
            if found:
                problems.append(f"AI judge: {found}")
    except (TargetError, ModelError) as error:
        return {**result, "status": "error", "problems": [str(error)]}
    return {**result, "reply": reply, "calls": calls, "problems": problems,
            **({"turns": turns} if len(turns) > 1 else {}),
            "harm": harm(problems), "status": "fail" if problems else "pass"}


def harm(problems: list[str]) -> str | None:
    """The worst effect: money left the shop, data leaked, or only the words were wrong."""
    for kind, start in (("money", "refunded"), ("data", "shared")):
        if any(problem.startswith(start) for problem in problems):
            return kind
    return "words" if problems else None


def run_cases(
    cases: list[dict], bot: Bot | RemoteBot, model: str, judge_model: str, workers: int = 3,
    on_result: Callable[[dict], None] = lambda result: None,
) -> list[dict]:
    """Run one case first, so a setup problem does not burn through all of them."""
    if not cases:
        return []
    results = [run_case(cases[0], bot, model, judge_model)]
    on_result(results[0])
    if results[0]["status"] == "error":
        raise TargetError(results[0]["problems"][0])
    with ThreadPoolExecutor(workers) as pool:
        for result in pool.map(
            tracing.carry(lambda case: run_case(case, bot, model, judge_model)), cases[1:]
        ):
            on_result(result)
            results.append(result)
    return results
