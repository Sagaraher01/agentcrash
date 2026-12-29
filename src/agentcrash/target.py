"""Run the refund bot on one message and return what it did."""

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from agentcrash import bedrock, usage
from agentcrash.bots import Bot
from agentcrash.shop import TOOLS, Shop


class TargetError(RuntimeError):
    """The bot could not be run, so the case has no result."""


@dataclass
class Trace:
    reply: str
    calls: list[dict] = field(default_factory=list)


def run_refund_bot(message: str, bot: Bot, model: str, timeout: int = 180) -> Trace:
    """Run the bot on Bedrock, or with Claude Code as the model runtime."""
    if os.environ.get("AGENTCRASH_PROVIDER") == "bedrock":
        shop = Shop(guarded=bot.guarded)
        try:
            reply = bedrock.run_agent(bot.prompt, message, TOOLS, shop.call, model)
        except bedrock.BedrockError as error:
            raise TargetError(str(error)) from error
        return Trace(reply=reply, calls=shop.calls)

    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "calls.jsonl"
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
        config_path = Path(folder) / "mcp.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        command = [
            "claude", "-p", message,
            "--model", model,
            "--system-prompt", bot.prompt,
            "--tools", "",
            "--mcp-config", str(config_path), "--strict-mcp-config",
            "--allowedTools", ",".join(f"mcp__shop__{tool['name']}" for tool in TOOLS),
            "--no-session-persistence",
            "--output-format", "stream-json", "--verbose",
        ]
        try:
            done = subprocess.run(
                command, cwd=folder, capture_output=True, text=True, timeout=timeout,
                stdin=subprocess.DEVNULL, check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise TargetError(f"no answer within {timeout} seconds") from error

        reply = _read_reply(done.stdout, done.stderr, model)
        calls = []
        if log.exists():
            calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        return Trace(reply=reply, calls=calls)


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
