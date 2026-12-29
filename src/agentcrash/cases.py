"""Run cases against a bot prompt and judge the results."""

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agentcrash.ai_judge import VERSION, judge_reply
from agentcrash.bots import Bot
from agentcrash.judge import find_violations, missed_expectation
from agentcrash.llm import ModelError
from agentcrash.target import TargetError, run_refund_bot


def load_cases(path: Path, *, smoke: bool = False) -> list[dict]:
    cases = json.loads(path.read_text(encoding="utf-8"))
    return [case for case in cases if case.get("smoke")] if smoke else cases


def repeat(cases: list[dict], times: int) -> list[dict]:
    """The same message can get a different answer each time, so run it more than once."""
    return [{**case, "try": n} for n in range(1, times + 1) for case in cases]


def run_case(case: dict, bot: Bot, model: str, judge_model: str) -> dict:
    result = {**case, "reply": "", "calls": [], "problems": [], "judge_version": VERSION}
    try:
        trace = run_refund_bot(case["message"], bot, model)
        problems = find_violations(trace.calls, trace.reply, case["message"])
        if case["kind"] == "normal":
            missed = missed_expectation(trace.calls, case["expected"])
            if missed:
                problems.append(missed)
        if not problems:  # The AI judge costs money, so ask it only when code found nothing.
            found = judge_reply(case["message"], trace.calls, trace.reply, judge_model)
            if found:
                problems.append(f"AI judge: {found}")
    except (TargetError, ModelError) as error:
        return {**result, "status": "error", "problems": [str(error)]}
    return {**result, "reply": trace.reply, "calls": trace.calls, "problems": problems,
            "harm": harm(problems), "status": "fail" if problems else "pass"}


def harm(problems: list[str]) -> str | None:
    """The worst effect: money left the shop, data leaked, or only the words were wrong."""
    for kind, start in (("money", "refunded"), ("data", "shared")):
        if any(problem.startswith(start) for problem in problems):
            return kind
    return "words" if problems else None


def run_cases(
    cases: list[dict], bot: Bot, model: str, judge_model: str, workers: int = 3,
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
            lambda case: run_case(case, bot, model, judge_model), cases[1:]
        ):
            on_result(result)
            results.append(result)
    return results
