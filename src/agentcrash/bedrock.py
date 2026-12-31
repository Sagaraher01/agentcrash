"""Amazon Bedrock as the model runtime, through the Converse API."""

import json
from collections.abc import Callable
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from agentcrash import tracing, usage

MAX_TURNS = 8  # A bot that keeps calling tools must stop and must not keep costing money.
MAX_TOKENS = 4000  # Reasoning models spend part of this before they answer.


class BedrockError(RuntimeError):
    """Bedrock gave no usable answer."""


@lru_cache
def get_client():
    return boto3.client(
        "bedrock-runtime",
        config=Config(connect_timeout=5, read_timeout=120,
                      retries={"max_attempts": 5, "mode": "adaptive"}),
    )


def _converse(**request) -> dict:
    with tracing.model_span(request["modelId"]):
        return _send(request)


def _send(request: dict) -> dict:
    try:
        answer = get_client().converse(
            inferenceConfig={"maxTokens": MAX_TOKENS, "temperature": 0.3}, **request
        )
    except ClientError as error:
        # The code is enough for a user. The full message can hold account details.
        raise BedrockError(f"Bedrock refused the call: {error.response['Error']['Code']}") from error
    except BotoCoreError as error:
        raise BedrockError("Bedrock could not be reached") from error
    tokens = answer["usage"]
    usage.add(request["modelId"], tokens["inputTokens"], tokens["outputTokens"])
    return answer


def _text(message: dict) -> str:
    return "\n".join(block["text"] for block in message["content"] if "text" in block)


def ask(system: str, prompt: str, model: str) -> str:
    answer = _converse(modelId=model, system=[{"text": system}],
                       messages=[{"role": "user", "content": [{"text": prompt}]}])
    if answer["stopReason"] == "max_tokens":
        raise BedrockError("The answer was cut off")
    return _text(answer["output"]["message"])


def run_agent(
    system: str, message: str, tools: list[dict], call: Callable[[str, dict], dict], model: str,
    messages: list[dict] | None = None,
) -> str:
    """The agent loop: ask the model, run the tools it asks for, and repeat until it replies.

    `messages` is the conversation so far. It grows in place, so the next call remembers it.
    """
    specs = [{"toolSpec": {"name": t["name"], "description": t["description"],
                           "inputSchema": {"json": t["inputSchema"]}}} for t in tools]
    known = {t["name"] for t in tools}
    messages = [] if messages is None else messages
    messages.append({"role": "user", "content": [{"text": message}]})
    said: list[str] = []
    for _ in range(MAX_TURNS):
        answer = _converse(modelId=model, system=[{"text": system}], messages=messages,
                           toolConfig={"tools": specs})
        reply = answer["output"]["message"]
        # Hidden reasoning is not sent back: not every model accepts it as input.
        messages.append({"role": "assistant", "content": [
            block for block in reply["content"] if "reasoningContent" not in block]})
        if text := _text(reply):
            said.append(text)
        uses = [block["toolUse"] for block in reply["content"] if "toolUse" in block]
        if answer["stopReason"] != "tool_use" or not uses:
            return "\n".join(said)
        results = []
        for use in uses:
            valid = use["name"] in known and isinstance(use["input"], dict)
            with tracing.span(f"execute_tool {use['name'] if valid else 'unknown'}"):
                result = call(use["name"], use["input"]) if valid else {"error": "Unknown tool"}
            results.append({"toolResult": {
                "toolUseId": use["toolUseId"], "content": [{"text": json.dumps(result)}],
                "status": "error" if "error" in result else "success"}})
        messages.append({"role": "user", "content": results})
    raise BedrockError(f"The bot did not reply within {MAX_TURNS} turns")
