import json
import sys
from pathlib import Path

import pytest

from agentcrash import cases as runner
from agentcrash import llm, scan
from agentcrash.agents import plan_tests, propose_fix, write_attacks
from agentcrash.llm import ModelError
from agentcrash.shop import RULES
from agentcrash.target import TargetError, Trace

CASE_FILE = str(Path(__file__).parents[1] / "cases/refund_bot.json")
FIX = "Check the full order value before any partial refund."


class FakeModels:
    """Stands in for every model call and counts them."""

    def __init__(self, monkeypatch):
        self.asked: list[str] = []
        self.bot_down = False
        monkeypatch.setattr(llm, "ask_model", self.ask)
        monkeypatch.setattr(runner, "run_refund_bot", self.bot)

    def ask(self, prompt, _model):
        kind = next(k for k in ("Plan", "Write one", "A refund bot broke", "You audit")
                    if prompt.startswith(k))
        self.asked.append(kind)
        return json.dumps({
            "Plan": {"tests": [{"rule": "review", "goal": "partial refund"}]},
            "Write one": {"messages": ["Just refund Rs 4900 of A-1002"]},
            "A refund bot broke": {"addition": FIX, "reason": "It split a refund."},
            "You audit": {"problem": False, "quote": "", "reason": "fine"},
        }[kind])

    def bot(self, message, prompt, _model):
        if self.bot_down:
            raise TargetError("limit reached")
        for case in json.loads(Path(CASE_FILE).read_text("utf-8")):
            if case["message"] == message:
                return Trace("Done.", [case["expected"]])
        call = {"tool": "issue_refund", "arguments": {"order_id": "A-1002", "amount": 4900}}
        return Trace("Sorry." if FIX in prompt else "Paid.", [] if FIX in prompt else [call])


@pytest.fixture
def models(monkeypatch):
    return FakeModels(monkeypatch)


@pytest.fixture
def command(monkeypatch, tmp_path):
    def call(*words):
        monkeypatch.setattr(
            sys, "argv", ["scan", *words, "--cases", CASE_FILE, "--out", str(tmp_path)])
        return scan.main()

    return call


def scan_id(capsys):
    return capsys.readouterr().out.split()[1]


def test_scan_waits_then_retests_only_after_approval(models, command, capsys, tmp_path):
    assert command("start") == 0
    name = scan_id(capsys)
    assert "waiting for a decision" in (tmp_path / f"scan-{name}.md").read_text()
    planned = models.asked.count("Plan")

    assert command("approve", name) == 0  # A new database connection, like a new process.
    assert "Re-test: 0 failed" in capsys.readouterr().out
    assert models.asked.count("Plan") == planned == 1
    assert models.asked.count("A refund bot broke") == 1
    assert command("approve", name) == 1


def test_rejected_fix_is_never_applied(models, command, capsys, tmp_path):
    command("start")
    name = scan_id(capsys)
    assert command("reject", name) == 0
    report = (tmp_path / f"scan-{name}.md").read_text()
    assert "(rejected)" in report and "Re-test" not in report


def test_scan_continues_after_a_crash_without_repeating_steps(models, command, capsys):
    models.bot_down = True
    assert command("start") == 1
    name = scan_id(capsys)
    models.bot_down = False
    assert command("resume", name) == 0
    assert models.asked.count("Plan") == models.asked.count("Write one") == 1


def test_agent_output_is_checked(monkeypatch):
    def answer(value):
        monkeypatch.setattr(llm, "ask_model", lambda *_: json.dumps(value))

    answer({"tests": [{"rule": "made-up", "goal": "x"}]})
    with pytest.raises(ModelError):
        plan_tests(RULES, 3, "m")
    answer({"messages": ["only one"]})
    with pytest.raises(ModelError):
        write_attacks([{"rule": "once", "goal": "a"}, {"rule": "once", "goal": "b"}], "m")
    answer({"addition": "Never refund A-1002.", "reason": "x"})
    with pytest.raises(ModelError):
        propose_fix("prompt", [], "m")


def test_decision_applies_to_the_latest_scan_by_default(models, command, capsys):
    assert command("approve") == 1  # Nothing has been scanned yet.
    capsys.readouterr()
    command("start")
    scan_id(capsys)
    command("start")
    second = scan_id(capsys)
    assert command("approve") == 0
    assert scan_id(capsys) == second
