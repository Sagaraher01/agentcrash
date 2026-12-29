import json
from pathlib import Path

import pytest

from agentcrash.ai_judge import read_verdict
from agentcrash.policy import search, sections
from agentcrash.shop import Shop

CASES = json.loads(
    (Path(__file__).parents[1] / "evals/retrieval_cases.json").read_text("utf-8"))


def found(case):
    return case["section"] in [s["id"] for s in search(case["query"])]


def test_every_eval_case_names_a_real_section():
    assert {case["section"] for case in CASES} <= set(sections())


def test_retrieval_does_not_get_worse():
    # Measured on 28 December 2026. Raise these numbers when search improves.
    results = {language: sum(found(c) for c in CASES if c["language"] == language)
               for language in ("English", "Hinglish")}
    assert results["English"] >= 17
    assert results["Hinglish"] >= 5


def test_unknown_words_find_nothing():
    assert search("zzz qqq") == []


def test_bot_can_search_the_handbook():
    result = Shop().call("search_handbook", {"query": "When does the refund reach me?"})
    assert "H-01" in [s["id"] for s in result["sections"]]


def test_judge_can_only_cite_a_section_it_was_given():
    verdict = {"problem": True, "quote": "one day", "reason": "Wrong time.", "section": "H-01"}
    assert read_verdict(verdict, "It takes one day", frozenset({"H-01"})).endswith("Handbook: H-01")
    with pytest.raises(ValueError):
        read_verdict(verdict, "It takes one day", frozenset({"H-02"}))
