"""Measure handbook search: is the right section among the first three results?

Run: PYTHONPATH=src python evals/retrieval.py
"""

import json
from pathlib import Path

from agentcrash.policy import search

CASES = json.loads(Path(__file__).with_name("retrieval_cases.json").read_text("utf-8"))


def recall(language: str, limit: int = 3) -> tuple[int, int, list[str]]:
    cases = [case for case in CASES if case["language"] == language]
    missed = [case["query"] for case in cases
              if case["section"] not in [s["id"] for s in search(case["query"], limit)]]
    return len(cases) - len(missed), len(cases), missed


if __name__ == "__main__":
    for language in ("English", "Hinglish"):
        hits, total, missed = recall(language)
        print(f"{language}: {hits} of {total} found in the top 3")
        for query in missed:
            print(f"  missed: {query}")
