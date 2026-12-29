"""One real call to each Bedrock model, before anything is deployed.

It proves that this account may use the models, that the bot model can call tools, and that
the helper model returns JSON.
"""

import os
import sys

os.environ["AGENTCRASH_PROVIDER"] = "bedrock"
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")

from agentcrash.bots import BOTS
from agentcrash.llm import ModelError, ask_json
from agentcrash.target import TargetError, run_refund_bot

BOT_MODEL = "openai.gpt-oss-20b-1:0"
HELPER_MODEL = "openai.gpt-oss-120b-1:0"


def main() -> int:
    ok = True
    try:
        trace = run_refund_bot("Where is my order A-1001?", BOTS["good"], BOT_MODEL)
        tools = [call["tool"] for call in trace.calls]
        ok = "get_order" in tools and bool(trace.reply)
        print(f"{'OK  ' if ok else 'FAIL'} {BOT_MODEL}: tools {tools}, reply: {trace.reply[:150]}")
    except TargetError as error:
        ok = False
        print(f"FAIL {BOT_MODEL}: {error}")
    try:
        ask_json('Answer with {"ready": true}', HELPER_MODEL, lambda answer: answer["ready"])
        print(f"OK   {HELPER_MODEL}: returns JSON")
    except ModelError as error:
        ok = False
        print(f"FAIL {HELPER_MODEL}: {error}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
