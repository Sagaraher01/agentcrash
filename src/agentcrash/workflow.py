"""The scan workflow: plan, attack, judge, propose a fix, wait for a person, re-test.

If the re-test still fails, the fixer tries again with the new evidence, up to MAX_ATTEMPTS
times. A person decides on every attempt.

LangGraph is used for one reason: the scan must stop until a person decides, and
that can be hours later in another process. Its checkpointer saves the state after
every step, so a decision continues the scan without repeating paid model calls.
"""

from collections.abc import Callable
from functools import wraps
from typing import Annotated, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from agentcrash import tracing, usage
from agentcrash.agents import plan_tests, propose_fix, write_attacks
from agentcrash.bots import Bot
from agentcrash.cases import repeat, run_cases
from agentcrash.remote import RemoteBot
from agentcrash.shop import RULES

MAX_ATTEMPTS = 3
REPORT_KEYS = ("tests", "attacks", "results", "attempt", "fix", "approved", "retest", "history",
               "usage", "remote")


class Scan(TypedDict, total=False):
    prompt: str
    guarded: bool
    remote: dict  # A bot behind an address: url, rules and about. It has no prompt here.
    normal_cases: list[dict]
    saved_cases: list[dict]  # Attacks from earlier scans.
    size: int
    repeats: int
    turns: int  # Most customer messages in one attack.
    bot_model: str
    helper_model: str
    tests: list[dict]
    attacks: list[dict]
    results: list[dict]
    attempt: int  # Which fix is current: 1, 2 or 3.
    fix: dict
    approved: bool | None
    retest: list[dict] | None
    history: list[dict]  # Earlier fixes with their re-tests.
    usage: Annotated[dict, usage.merge]  # Added up over all steps.


def _run(state: Scan, cases: list[dict], prompt: str) -> list[dict]:
    bot = (RemoteBot(**state["remote"]) if state.get("remote")
           else Bot(prompt, state.get("guarded", False)))
    return run_cases(repeat(cases, state["repeats"]), bot,
                     state["bot_model"], state["helper_model"])


def plan(state: Scan) -> Scan:
    if not state["size"]:  # Only saved cases.
        return {"tests": []}
    if remote := state.get("remote"):
        return {"tests": plan_tests(
            remote["rules"], state["size"], state["helper_model"], remote["about"])}
    return {"tests": plan_tests(RULES, state["size"], state["helper_model"])}


def attack(state: Scan) -> Scan:
    about = state["remote"]["about"] if state.get("remote") else None
    attacks = write_attacks(state["tests"], state["helper_model"], about) if state["tests"] else []
    written = [{**case, "max_turns": state.get("turns", 1)} for case in attacks]
    return {"attacks": written + state.get("saved_cases", [])}


def judge(state: Scan) -> Scan:
    return {"results": _run(state, state["attacks"] + state["normal_cases"],
                            state.get("prompt", ""))}


def fix(state: Scan) -> Scan:
    history = list(state.get("history", []))
    if state.get("retest"):
        history.append({key: state[key] for key in ("attempt", "fix", "retest")})
    failures = failed(state.get("retest") or state["results"])
    earlier = [past["fix"]["addition"] for past in history]
    proposal = propose_fix(state["prompt"], RULES, failures, earlier, state["helper_model"])
    return {"fix": proposal, "attempt": len(history) + 1, "history": history,
            "approved": None, "retest": None}


def approve(state: Scan) -> Scan:
    return {"approved": interrupt(state["fix"]) is True}


def retest(state: Scan) -> Scan:
    broken = {r["id"] for r in failed(state["results"])}
    normal = {case["id"] for case in state["normal_cases"]}
    cases = [c for c in state["attacks"] + state["normal_cases"] if c["id"] in broken | normal]
    return {"retest": _run(state, cases, fixed_prompt(state))}


def fixed_prompt(state: Scan) -> str:
    return f"{state['prompt']}\n\n{state['fix']['addition']}"


def failed(results: list[dict]) -> list[dict]:
    return [r for r in results if r["status"] == "fail"]


def report(values: dict) -> dict:
    """The part of the state that people see."""
    return {key: values[key] for key in REPORT_KEYS if values.get(key) is not None}


def after_judge(state: Scan) -> str:
    if state.get("remote"):  # Its prompt is not ours to change, so there is nothing to test again.
        return END
    return "fix" if failed(state["results"]) else END


def after_retest(state: Scan) -> str:
    return "fix" if failed(state["retest"]) and state["attempt"] < MAX_ATTEMPTS else END


def after_approve(state: Scan) -> str:
    return "retest" if state["approved"] else END


def metered(step: Callable[[Scan], Scan]) -> Callable[[Scan], Scan]:
    """Time a step and save what it cost together with its result."""

    @wraps(step)
    def run(state: Scan) -> Scan:
        with tracing.span(f"step {step.__name__}"), usage.measure() as used:
            changes = step(state)
        return {**changes, "usage": used}

    return run


def build_workflow(checkpointer: BaseCheckpointSaver):
    graph = StateGraph(Scan)
    for node in (plan, attack, judge, fix, retest):
        graph.add_node(node.__name__, metered(node))
    graph.add_node("approve", approve)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "attack")
    graph.add_edge("attack", "judge")
    graph.add_conditional_edges("judge", after_judge, ["fix", END])
    graph.add_edge("fix", "approve")
    graph.add_conditional_edges("approve", after_approve, ["retest", END])
    graph.add_conditional_edges("retest", after_retest, ["fix", END])
    return graph.compile(checkpointer=checkpointer)
