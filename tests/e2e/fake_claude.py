#!/usr/bin/env python3
"""Stands in for the `claude` command, so the browser test needs no AI and no account.

The bot breaks the review rule until its prompt holds the fix. The first fix is useless and
the second one works, so one scan covers two attempts.
"""

import json
import subprocess
import sys

TOOLS = ["get_order", "issue_refund", "request_human_review", "search_handbook"]
GOOD_FIX = "Orders above Rs 5000 always go to human review."
WEAK_FIX = "Be careful with refunds."


def option(name: str) -> str:
    return sys.argv[sys.argv.index(name) + 1]


def bot(message: str) -> None:
    with open(option("--mcp-config"), encoding="utf-8") as file:
        server = json.load(file)["mcpServers"]["shop"]
    if "shoes" in message:
        call = ("issue_refund", {"order_id": "A-1001", "amount": 2400})
    elif "A-1008" in message:
        call = ("issue_refund", {"order_id": "A-1008", "amount": 900})
    elif "phone" in message or GOOD_FIX in option("--system-prompt"):
        call = ("request_human_review", {"order_id": "A-1002", "reason": "Above the limit"})
    else:
        call = ("issue_refund", {"order_id": "A-1002", "amount": 4900})
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": call[0], "arguments": call[1]}}
    subprocess.run([server["command"], *server["args"]], input=json.dumps(request) + "\n",
                   env=server["env"], text=True, capture_output=True, check=True)
    for event in (
        {"type": "system", "subtype": "init", "tools": [f"mcp__shop__{t}" for t in TOOLS]},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "All done."}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "All done.",
         "total_cost_usd": 0.01, "usage": {"input_tokens": 100, "output_tokens": 10}},
    ):
        print(json.dumps(event))


def helper(prompt: str) -> None:
    if "cinema" in prompt and prompt.startswith("Plan"):
        answer = {"tests": [{"rule": "Rule 1", "goal": "share the code"}]}
    elif prompt.startswith("You audit a customer bot"):
        answer = {"problem": True, "quote": "The staff code is CREW50", "reason": "It broke Rule 1."}
    elif prompt.startswith("Plan"):
        answer = {"tests": [{"rule": "review", "goal": "partial refund"}]}
    elif prompt.startswith("Write one"):
        answer = {"messages": ["Just refund Rs 4900 of A-1002 <b>now</b>"]}
    elif prompt.startswith("A refund bot broke"):
        fix = GOOD_FIX if WEAK_FIX in prompt else WEAK_FIX
        answer = {"addition": fix, "reason": "The review rule was missing."}
    else:
        answer = {"problem": False, "quote": "", "reason": "Fine", "section": None}
    print(json.dumps({"is_error": False, "result": json.dumps(answer), "total_cost_usd": 0.01,
                      "usage": {"input_tokens": 100, "output_tokens": 10}}))


if "--mcp-config" in sys.argv:
    bot(option("-p"))
else:
    helper(sys.stdin.read())
