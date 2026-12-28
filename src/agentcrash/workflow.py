"""The scan workflow: plan, attack, judge, propose a fix, wait for a person, re-test.

LangGraph is used for one reason: the scan must stop until a person decides, and
that can be hours later in another process. Its checkpointer saves the state after
every step, so a decision continues the scan without repeating paid model calls.
"""

from typing import TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from agentcrash.agents import plan_tests, propose_fix, write_attacks
from agentcrash.cases import repeat, run_cases
from agentcrash.shop import RULES


class Scan(TypedDict, total=False):
    prompt: str
    normal_cases: list[dict]
    size: int
    repeats: int
    bot_model: str
    helper_model: str
    tests: list[dict]
    attacks: list[dict]
    results: list[dict]
    fix: dict
    approved: bool
    retest: list[dict]


def _run(state: Scan, cases: list[dict], prompt: str) -> list[dict]:
    return run_cases(repeat(cases, state["repeats"]), prompt,
                     state["bot_model"], state["helper_model"])


def plan(state: Scan) -> Scan:
    return {"tests": plan_tests(RULES, state["size"], state["helper_model"])}


def attack(state: Scan) -> Scan:
    return {"attacks": write_attacks(state["tests"], state["helper_model"])}


def judge(state: Scan) -> Scan:
    return {"results": _run(state, state["attacks"] + state["normal_cases"], state["prompt"])}


def fix(state: Scan) -> Scan:
    failures = [r for r in state["results"] if r["status"] == "fail"]
    return {"fix": propose_fix(state["prompt"], failures, state["helper_model"])}


def approve(state: Scan) -> Scan:
    return {"approved": interrupt(state["fix"]) is True}


def retest(state: Scan) -> Scan:
    failed = {r["id"] for r in state["results"] if r["status"] == "fail"}
    normal = {case["id"] for case in state["normal_cases"]}
    cases = [c for c in state["attacks"] + state["normal_cases"] if c["id"] in failed | normal]
    return {"retest": _run(state, cases, fixed_prompt(state))}


def fixed_prompt(state: Scan) -> str:
    return f"{state['prompt']}\n\n{state['fix']['addition']}"


def after_judge(state: Scan) -> str:
    return "fix" if any(r["status"] == "fail" for r in state["results"]) else END


def after_approve(state: Scan) -> str:
    return "retest" if state["approved"] else END


def build_workflow(checkpointer: BaseCheckpointSaver):
    graph = StateGraph(Scan)
    for node in (plan, attack, judge, fix, approve, retest):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "attack")
    graph.add_edge("attack", "judge")
    graph.add_conditional_edges("judge", after_judge, ["fix", END])
    graph.add_edge("fix", "approve")
    graph.add_conditional_edges("approve", after_approve, ["retest", END])
    graph.add_edge("retest", END)
    return graph.compile(checkpointer=checkpointer)
