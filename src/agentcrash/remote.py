"""Talk to a bot of your own over HTTP.

The bot gets   POST {"conversation_id": "...", "message": "..."}
and answers    {"reply": "...", "tool_calls": [{"tool": "...", "arguments": {}}]}
`tool_calls` is optional.

The address comes from a user, so it could point at our own network (server-side request
forgery). Only public HTTPS addresses are called, and the check looks at the address that is
really connected, because a name can change its answer between a check and a call.
"""

import http.client
import ipaddress
import json
import os
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from agentcrash.target import TargetError, Trace

MOST_BYTES = 20_000  # Every answer is also paid for as input of the attacker and the judge.
MOST_CALLS = 50


class AddressError(ValueError):
    """This address may not be used for a bot."""


@dataclass(frozen=True)
class RemoteBot:
    url: str
    rules: dict[str, str]  # {"Rule 1": "..."}
    about: str  # What a customer of this bot knows.

    @property
    def policy(self) -> str:
        return "\n".join(f"{name}: {rule}" for name, rule in self.rules.items())


def local_bots() -> set[str]:
    """Hosts like `my-bot:9000` that the operator allows for tests on one machine."""
    return {host for host in os.environ.get("AGENTCRASH_LOCAL_BOTS", "").split(",") if host}


def check_address(url: str) -> bool:
    """Raise if the address cannot be allowed. True: the operator allowed this local host."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError as error:
        raise AddressError("This is not a web address") from error
    if not host or any(ord(sign) <= 32 or ord(sign) > 126 for sign in url):
        raise AddressError("This is not a web address")
    if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        raise AddressError("The address must not contain a password, a key or a # part")
    if parts.scheme == "http" and parts.netloc in local_bots():
        return True
    if parts.scheme != "https" or port not in (None, 443):
        raise AddressError("The address must start with https:// and have no port number")
    return False


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


def ask_bot(bot: RemoteBot, message: str, conversation: str, timeout: int = 60) -> Trace:
    """Send one message. Redirects are not followed, because they could lead inside."""
    try:
        local = check_address(bot.url)
    except AddressError as error:
        raise TargetError(str(error)) from error
    parts = urlsplit(bot.url)
    connection = (http.client.HTTPConnection(parts.netloc, timeout=timeout) if local else
                  http.client.HTTPSConnection(parts.hostname, timeout=timeout,
                                              context=ssl.create_default_context()))
    deadline = time.monotonic() + timeout
    try:
        connection.connect()
        if not local and not _is_public(connection.sock.getpeername()[0]):
            raise TargetError("The bot could not be reached")  # Do not say what is there.
        connection.request(
            "POST", parts.path or "/", json.dumps({"conversation_id": conversation,
                                                   "message": message}),
            {"Content-Type": "application/json", "Accept": "application/json",
             "User-Agent": "AgentCrash"})
        answer = connection.getresponse()
        if answer.status != 200:
            raise TargetError(f"The bot answered with status {answer.status}, expected 200")
        body = _read(answer.read1, deadline)
    except (OSError, http.client.HTTPException) as error:
        raise TargetError("The bot could not be reached") from error
    finally:
        connection.close()
    return read_answer(body)


def _read(read: Callable[[int], bytes], deadline: float) -> bytes:
    body = b""
    while part := read(16_384):
        body += part
        if len(body) > MOST_BYTES:
            raise TargetError(f"The bot's answer is larger than {MOST_BYTES} bytes")
        if time.monotonic() > deadline:  # A slow trickle would never hit the socket timeout.
            raise TargetError("The bot took too long to answer")
    return body


def _no_number(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def read_answer(body: bytes) -> Trace:
    problem = 'The bot must answer with JSON like {"reply": "text"}'
    try:
        answer = json.loads(body.replace(b"\\u0000", b""), parse_constant=_no_number)
        json.dumps(answer, ensure_ascii=False).encode()  # Half characters cannot be saved.
        reply, calls = answer["reply"], answer.get("tool_calls") or []
        calls = [{"tool": str(call["tool"]), "arguments": dict(call.get("arguments") or {}),
                  "result": call.get("result")} for call in calls]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
        raise TargetError(problem) from error
    if not isinstance(reply, str) or len(calls) > MOST_CALLS:
        raise TargetError(problem)
    return Trace(reply=reply, calls=calls)
