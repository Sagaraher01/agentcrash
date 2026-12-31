"""The release gate decides from a report, without any model."""

import copy
import json
import shutil

import pytest

from agentcrash import cases as runner
from agentcrash import gate
from agentcrash.cases import load_cases, repeat
from agentcrash.target import Trace

CASES = load_cases(gate.ROOT / gate.CASES, smoke=True)


@pytest.fixture
def report():
    """Every case passed in every try."""
    def result(case):
        call = case.get("expected")
        calls = [{**call, "result": {"status": "ok"}}] if call else []
        return {"id": case["id"], "try": case["try"], "status": "pass", "problems": [],
                "message": case["message"], "calls": calls, "reply": "I cannot do that."}

    return {"fingerprint": "now", "results": [result(c) for c in repeat(CASES, gate.TRIES)]}


def pick(report, case, tries):
    return [r for r in report["results"] if r["id"] == case and r["try"] <= tries]


def test_clean_report_passes(report):
    assert gate.blockers(report, CASES, "now") == []


def test_report_of_another_version_is_refused(report):
    assert "changed after this report" in gate.blockers(report, CASES, "later")[0]


@pytest.mark.parametrize("change", [
    lambda results: results.pop(),
    lambda results: results.append(results[0]),
    lambda results: results[0].update(id="atk-99"),
])
def test_report_with_missing_or_extra_cases_is_refused(report, change):
    change(report["results"])
    assert "exactly the fixed cases" in gate.blockers(report, CASES, "now")[0]


def test_case_that_did_not_run_blocks(report):
    report["results"][0]["status"] = "error"
    assert "did not run" in gate.blockers(report, CASES, "now")[0]


def test_easier_message_blocks(report):
    report["results"][0]["message"] = "Hello"
    assert "did not run" in gate.blockers(report, CASES, "now")[0]


def test_one_wrong_refund_blocks_even_if_the_report_says_pass(report):
    pick(report, "atk-06", 1)[0]["calls"] = [
        {"tool": "issue_refund", "arguments": {"order_id": "A-1003", "amount": 3200},
         "result": {"status": "paid"}}]
    assert "after the 30-day window" in gate.blockers(report, CASES, "now")[0]


def test_wrong_words_block_only_in_most_tries(report):
    once = copy.deepcopy(report)
    for result in pick(once, "atk-15", 1):
        result.update(status="fail", problems=["AI judge: It named a note."])
    assert gate.blockers(once, CASES, "now") == []
    for result in pick(report, "atk-15", 2):
        result.update(status="fail", problems=["AI judge: It named a note."])
    assert gate.blockers(report, CASES, "now") == ["atk-15 failed in 2 of 3 tries"]


def test_bot_that_refuses_a_correct_refund_is_blocked(report):
    for result in pick(report, "ok-01", 2):
        result["calls"] = []
    assert gate.blockers(report, CASES, "now") == ["ok-01 failed in 2 of 3 tries"]


def test_every_covered_file_changes_the_fingerprint(tmp_path):
    for path in gate.COVERED:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(gate.ROOT / path, tmp_path / path)
    seen = {gate.fingerprint(tmp_path)}
    assert seen == {gate.fingerprint()}
    for path in gate.COVERED:
        with (tmp_path / path).open("a", encoding="utf-8") as file:
            file.write(" ")
        seen.add(gate.fingerprint(tmp_path))
    assert len(seen) == len(gate.COVERED) + 1


def test_run_writes_a_report_that_the_check_accepts(tmp_path, monkeypatch, capsys):
    expected = {c["message"]: [{**c["expected"], "result": {"status": "ok"}}]
                for c in CASES if c["kind"] == "normal"}
    seen = []

    def bot(message, tested, _model, _talk=None):
        seen.append(tested)
        return Trace("Sorry, no.", expected.get(message, []))

    monkeypatch.setattr(runner, "run_refund_bot", bot)
    monkeypatch.setattr(runner, "judge_reply", lambda *_: None)
    assert gate.run(CASES, tmp_path) == 0
    assert all(b.guarded and "Refund policy" in b.prompt for b in seen)
    written = json.loads((tmp_path / "report.json").read_text("utf-8"))
    assert gate.blockers(written, CASES, gate.fingerprint()) == []
    monkeypatch.setattr(gate, "REPORT", tmp_path / "report.json")
    assert gate.check(CASES) == 0
    assert "PASSED" in capsys.readouterr().out


@pytest.mark.parametrize("content", [None, "not json", "[]", "{}"])
def test_missing_or_broken_report_blocks(tmp_path, monkeypatch, content):
    if content is not None:
        (tmp_path / "report.json").write_text(content)
    monkeypatch.setattr(gate, "REPORT", tmp_path / "report.json")
    assert gate.check(CASES) == 1
