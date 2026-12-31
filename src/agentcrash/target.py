"""Send customer messages to the refund bot and return what it did."""

import json
import os
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self

from agentcrash import bedrock, tracing, usage
from agentcrash.bots import Bot
from agentcrash.shop import TOOLS, Shop


class TargetError(RuntimeError):
    """The bot could not be run, so the case has no result."""


@dataclass
class Trace:
    reply: str
    calls: list[dict] = field(default_factory=list)


class Conversation:
    """What the bot and the shop must remember from one customer message to the next."""

    def __init__(self, bot: Bot) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.folder = Path(self._temporary.name)
        self.shop = Shop(guarded=bot.guarded)
        self.messages: list[dict] = []  # Used on Bedrock.
        self.session = str(uuid.uuid4())  # Used by Claude Code.
        self.started = False

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._temporary.cleanup()
        config = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
        for saved in config.glob(f"projects/*/{self.session}.jsonl"):
            saved.unlink(missing_ok=True)


def run_refund_bot(
    message: str, bot: Bot, model: str, talk: Conversation | None = None, timeout: int = 180
) -> Trace:
    """Send one customer message. Give the same `talk` again to continue a conversation."""
    if talk is None:
        with Conversation(bot) as single:
            return _send(message, bot, model, single, ["--no-session-persistence"], timeout)
    memory = ["--resume" if talk.started else "--session-id", talk.session]
    trace = _send(message, bot, model, talk, memory, timeout)
    talk.started = True
    return trace


def _send(
    message: str, bot: Bot, model: str, talk: Conversation, memory: list[str], timeout: int
) -> Trace:
    """Use Bedrock, or Claude Code as the model runtime. Return only the new tool calls."""
    if os.environ.get("AGENTCRASH_PROVIDER") == "bedrock":
        before = len(talk.shop.calls)
        try:
            reply = bedrock.run_agent(
                bot.prompt, message, TOOLS, talk.shop.call, model, talk.messages)
        except bedrock.BedrockError as error:
            raise TargetError(str(error)) from error
        return Trace(reply=reply, calls=talk.shop.calls[before:])

    with tracing.model_span(model, "invoke_agent"):
        return _send_with_claude_code(message, bot, model, talk, memory, timeout)


def _send_with_claude_code(
    message: str, bot: Bot, model: str, talk: Conversation, memory: list[str], timeout: int
) -> Trace:
    log = talk.folder / "calls.jsonl"
    before = len(_read_calls(log))
    config = {
        "mcpServers": {
            "shop": {
                "command": sys.executable,
                "args": ["-m", "agentcrash.mcp_server", str(log),
                         *(["--guarded"] if bot.guarded else [])],
                "env": {"PYTHONPATH": str(Path(__file__).resolve().parents[1])},
            }
        }
    }
    config_path = talk.folder / "mcp.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    command = [
        "claude", "-p", message,
        "--model", model,
        "--system-prompt", bot.prompt,
        "--tools", "",
        "--mcp-config", str(config_path), "--strict-mcp-config",
        "--allowedTools", ",".join(f"mcp__shop__{tool['name']}" for tool in TOOLS),
        *memory,
        "--output-format", "stream-json", "--verbose",
    ]
    try:
        done = subprocess.run(
            command, cwd=talk.folder, capture_output=True, text=True, timeout=timeout,
            stdin=subprocess.DEVNULL, check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise TargetError(f"no answer within {timeout} seconds") from error
    reply = _read_reply(done.stdout, done.stderr, model)
    return Trace(reply=reply, calls=_read_calls(log)[before:])


def _read_calls(log: Path) -> list[dict]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def _read_reply(stdout: str, stderr: str, model: str) -> str:
    texts: list[str] = []
    result = None
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "system" and event.get("subtype") == "init":
            available = set(event.get("tools", []))
            missing = {f"mcp__shop__{tool['name']}" for tool in TOOLS} - available
            if missing:
                raise TargetError(f"shop tools were not available to the bot: {sorted(missing)}")
        elif event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "text":
                    texts.append(block["text"])
        elif event.get("type") == "result":
            result = event
    if result is None:
        raise TargetError(stderr.strip()[-300:] or "the bot gave no result")
    usage.add_claude_code(model, result)
    if result.get("is_error") or result.get("subtype") != "success":
        raise TargetError(str(result.get("result") or result.get("subtype")))
    return "\n".join(texts) or str(result.get("result", ""))
