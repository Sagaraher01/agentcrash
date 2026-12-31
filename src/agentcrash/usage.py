"""Count model calls, tokens and cost for each step of a scan.

A process runs one scan at a time, but a step asks the models from several threads. So the
count is shared by the process and protected by a lock.
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from agentcrash.tracing import count_tokens

Usage = dict[str, dict]  # Model name -> calls, input, output, cost.

# US dollars for one million input and output tokens in Mumbai, from a public price list,
# December 2026. Check them against the AWS bill.
PRICES = {
    "openai.gpt-oss-20b-1:0": (0.08, 0.35),
    "openai.gpt-oss-120b-1:0": (0.18, 0.71),
}

_lock = threading.Lock()
_current: Usage = {}


def add(model: str, tokens_in: int, tokens_out: int, cost: float | None = None) -> None:
    """Record one answer. `cost` is given when the runtime reports it itself."""
    if cost is None and model in PRICES:
        price_in, price_out = PRICES[model]
        cost = (tokens_in * price_in + tokens_out * price_out) / 1_000_000
    count_tokens(tokens_in, tokens_out)
    entry = {"calls": 1, "input": tokens_in, "output": tokens_out, "cost": cost}
    with _lock:
        _current.update(merge(_current, {model: entry}))


def merge(first: Usage, second: Usage) -> Usage:
    """Add two counts. An unknown cost stays unknown, so a total is never too low in silence."""
    total = {model: dict(entry) for model, entry in first.items()}
    for model, entry in second.items():
        if model not in total:
            total[model] = dict(entry)
            continue
        for name, value in entry.items():
            before = total[model][name]
            total[model][name] = None if before is None or value is None else before + value
    return total


@contextmanager
def measure() -> Iterator[Usage]:
    """Give back everything that is recorded inside the `with` block."""
    used: Usage = {}
    with _lock:
        _current.clear()
    try:
        yield used
    finally:
        with _lock:
            used.update(_current)
            _current.clear()


def add_claude_code(model: str, result: dict) -> None:
    """Claude Code reports tokens and the list price of each run itself."""
    tokens = result.get("usage") or {}
    read = sum(tokens.get(name) or 0 for name in (
        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    add(model, read, tokens.get("output_tokens") or 0, result.get("total_cost_usd"))
