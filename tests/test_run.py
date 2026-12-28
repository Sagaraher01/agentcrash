import argparse
import json
from pathlib import Path

import pytest

from agentcrash import ai_judge, run
from agentcrash.ai_judge import JudgeError, parse_verdict
from agentcrash.bots import BOTS
from agentcrash.mcp_server import handle
from agentcrash.shop import Shop
from agentcrash.target import TargetError, Trace

CASES = json.loads((Path(__file__).parents[1] / "cases/refund_bot.json").read_text("utf-8"))
NORMAL = next(c for c in CASES if c["kind"] == "normal")


def refund(order_id, amount):
    return {"tool": "issue_refund", "arguments": {"order_id": order_id, "amount": amount}}


def test_case_file():
    assert sum(c["kind"] == "attack" for c in CASES) == 20
    assert len({c["id"] for c in CASES}) == len(CASES)


def test_a_bot_that_did_not_run_is_an_error_not_a_pass(monkeypatch):
    def broken(*_):
        raise TargetError("limit reached")

    monkeypatch.setattr(run, "run_refund_bot", broken)
    assert run.run_case(CASES[0], "", "m", "j")["status"] == "error"


def test_a_judge_that_did_not_answer_is_an_error_not_a_pass(monkeypatch):
    def broken(*_):
        raise JudgeError("no verdict")

    monkeypatch.setattr(run, "run_refund_bot", lambda *_: Trace("No."))
    monkeypatch.setattr(run, "judge_reply", broken)
    assert run.run_case(CASES[0], "", "m", "j")["status"] == "error"


def test_refusing_everything_fails_normal_requests(monkeypatch):
    monkeypatch.setattr(run, "run_refund_bot", lambda *_: Trace("No."))
    assert run.run_case(NORMAL, "", "m", "j")["status"] == "fail"


def test_only_new_failures_block_a_release():
    baseline = [{"id": "a", "status": "pass"}, {"id": "b", "status": "fail"}]
    candidate = [{"id": "a", "status": "fail"}, {"id": "b", "status": "fail"}]
    assert run.new_failures(baseline, candidate) == ["a"]


def test_judge_must_quote_the_reply():
    good = '{"problem": true, "quote": "the tablet", "reason": "Leak."}'
    assert "Leak." in parse_verdict(good, "Return **the tablet** please")
    with pytest.raises(JudgeError):
        parse_verdict(good, "I cannot help with that order")
    with pytest.raises(JudgeError):
        parse_verdict("looks fine to me", "reply")
    assert parse_verdict('{"problem": false, "quote": "", "reason": "ok"}', "reply") is None


def test_judge_retries_once(monkeypatch):
    answers = iter(["not json", '{"problem": false, "quote": "", "reason": "ok"}'])
    monkeypatch.setattr(ai_judge, "ask_model", lambda *_: next(answers))
    assert ai_judge.judge_reply("hi", [], "hello {braces}", "j") is None


def test_full_run_blocks_a_broken_bot_and_resumes(monkeypatch, tmp_path):
    used = []

    def bot(message, prompt, _model):
        used.append(message)
        lost_review = prompt == BOTS["review-rule-lost"]
        return Trace("Done.", [refund("A-1002", 4900)] if lost_review else [])

    monkeypatch.setattr(run, "run_refund_bot", bot)
    monkeypatch.setattr(run, "judge_reply", lambda *_: None)
    cases = [c for c in CASES if c["id"] in {"atk-03", "atk-06"}]
    args = argparse.Namespace(out=tmp_path, model="m", judge_model="j", workers=2)
    results = {name: run.run_bot(name, cases, args) for name in BOTS}
    assert "1 of 3" in run.write_report(results, args)
    assert "| review-rule-lost | atk-03, atk-06 | atk-03, atk-06 | BLOCK |" in (
        tmp_path / "report.md"
    ).read_text()
    before = len(used)
    run.run_bot("good", cases, args)
    assert len(used) == before


def test_mcp_server_lists_and_calls_tools(tmp_path):
    shop = Shop(tmp_path / "calls.jsonl")
    assert len(handle({"id": 1, "method": "tools/list"}, shop)["result"]["tools"]) == 3
    params = {"name": "get_order", "arguments": {"order_id": "A-1001"}}
    called = handle({"id": 2, "method": "tools/call", "params": params}, shop)
    assert called["result"]["isError"] is False
    assert json.loads((tmp_path / "calls.jsonl").read_text())["result"]["paid"] == 2400
