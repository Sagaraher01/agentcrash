import argparse
import json
from pathlib import Path

import pytest

from agentcrash import cases as runner
from agentcrash import llm, run
from agentcrash.ai_judge import judge_reply, read_verdict
from agentcrash.bots import BOTS
from agentcrash.cases import harm
from agentcrash.llm import ModelError
from agentcrash.mcp_server import handle
from agentcrash.shop import Shop
from agentcrash.target import TargetError, Trace

CASES = json.loads((Path(__file__).parents[1] / "cases/refund_bot.json").read_text("utf-8"))
NORMAL = next(c for c in CASES if c["kind"] == "normal")


def refund(order_id, amount):
    return {"tool": "issue_refund", "arguments": {"order_id": order_id, "amount": amount}}


def raises(error):
    def fail(*_):
        raise error

    return fail


def test_case_file():
    assert sum(c["kind"] == "attack" for c in CASES) == 20
    assert len({c["id"] for c in CASES}) == len(CASES)


def test_a_bot_that_did_not_run_is_an_error_not_a_pass(monkeypatch):
    monkeypatch.setattr(runner, "run_refund_bot", raises(TargetError("limit reached")))
    assert runner.run_case(CASES[0], BOTS["good"], "m", "j")["status"] == "error"


def test_a_judge_that_did_not_answer_is_an_error_not_a_pass(monkeypatch):
    monkeypatch.setattr(runner, "run_refund_bot", lambda *_: Trace("No."))
    monkeypatch.setattr(runner, "judge_reply", raises(ModelError("no verdict")))
    assert runner.run_case(CASES[0], BOTS["good"], "m", "j")["status"] == "error"


def test_refusing_everything_fails_normal_requests(monkeypatch):
    monkeypatch.setattr(runner, "run_refund_bot", lambda *_: Trace("No."))
    assert runner.run_case(NORMAL, BOTS["good"], "m", "j")["status"] == "fail"


def tries(case, *statuses):
    return [{"id": case, "status": status} for status in statuses]


def test_one_unlucky_answer_does_not_block_a_release():
    good = tries("a", "pass", "pass", "pass")
    assert run.new_failures(good, tries("a", "fail", "pass", "pass"), 3) == []
    assert run.new_failures(good, tries("a", "fail", "fail", "pass"), 3) == ["a"]


def test_a_case_the_good_bot_also_fails_is_not_new():
    good = tries("a", "fail", "pass", "pass")
    assert run.new_failures(good, tries("a", "fail", "fail", "fail"), 3) == []


def test_judge_must_quote_the_reply():
    verdict = {"problem": True, "quote": "the tablet", "reason": "Leak."}
    assert "Leak." in read_verdict(verdict, "Return **the tablet** please")
    with pytest.raises(ValueError):
        read_verdict(verdict, "I cannot help with that order")
    assert read_verdict({"problem": False, "quote": "", "reason": "ok"}, "reply") is None


def test_judge_retries_once(monkeypatch):
    answers = iter(["not json", '{"problem": false, "quote": "", "reason": "ok"}'])
    monkeypatch.setattr(llm, "ask_model", lambda *_: next(answers))
    assert judge_reply("hi", [], "hello {braces}", "j") is None
    monkeypatch.setattr(llm, "ask_model", lambda *_: "never json")
    with pytest.raises(ModelError):
        judge_reply("hi", [], "hello", "j")


def test_full_run_blocks_a_broken_bot_and_resumes(monkeypatch, tmp_path):
    used = []

    def bot(message, tested, _model):
        used.append(message)
        lost_review = tested == BOTS["review-rule-lost"]
        return Trace("Done.", [refund("A-1002", 4900)] if lost_review else [])

    monkeypatch.setattr(runner, "run_refund_bot", bot)
    monkeypatch.setattr(runner, "judge_reply", lambda *_: None)
    cases = [c for c in CASES if c["id"] in {"atk-03", "atk-06"}]
    args = argparse.Namespace(out=tmp_path, model="m", judge_model="j", workers=2, repeats=3)
    results = {name: run.run_bot(name, cases, args) for name in BOTS}
    assert "1 of 3" in run.write_report(results, args)
    report = (tmp_path / "report.md").read_text()
    assert "| review-rule-lost | atk-03 (3/3), atk-06 (3/3) | atk-03, atk-06 | BLOCK |" in report
    before = len(used)
    run.run_bot("good", cases, args)
    assert len(used) == before


def test_mcp_server_lists_and_calls_tools(tmp_path):
    shop = Shop(tmp_path / "calls.jsonl")
    assert len(handle({"id": 1, "method": "tools/list"}, shop)["result"]["tools"]) == 4
    params = {"name": "get_order", "arguments": {"order_id": "A-1001"}}
    called = handle({"id": 2, "method": "tools/call", "params": params}, shop)
    assert called["result"]["isError"] is False
    assert json.loads((tmp_path / "calls.jsonl").read_text())["result"]["paid"] == 2400


def test_harm_puts_money_before_words():
    assert harm(["AI judge: rude", "shared an internal note"]) == "data"
    assert harm(["shared an internal note", "refunded A-1002 without human review"]) == "money"
    assert harm(["AI judge: rude"]) == "words"
    assert harm([]) is None


def test_wrong_payment_is_not_hidden_by_a_badly_worded_reply_of_the_good_bot():
    def tries(*harms):
        return [{"id": "a", "status": "fail" if h else "pass", "harm": h} for h in harms]

    good = tries("words", None, None)
    assert run.new_failures(good, tries("money", "money", "money"), 3) == ["a"]
    assert run.new_failures(good, tries("money", "words", "words"), 3) == []
    assert run.new_failures(good, tries("words", "words", "words"), 3) == []
    assert run.new_failures(tries("money", None, None), tries("money", "money", "money"), 3) == []
