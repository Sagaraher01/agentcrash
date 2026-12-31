"""A bot behind an address. The bots here run on this machine."""

import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from agentcrash import cases as runner
from agentcrash import remote
from agentcrash.remote import AddressError, RemoteBot, ask_bot, check_address, read_answer
from agentcrash.target import TargetError


@pytest.fixture
def bot(monkeypatch):
    """A small bot. `bot.answer` is (status, headers, body) and `bot.asked` what it received."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            server.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            status, headers, body = server.answer
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.asked, server.answer = [], (200, {}, b'{"reply": "Hello"}')
    server.host = f"127.0.0.1:{server.server_port}"
    server.subject = RemoteBot(f"http://{server.host}/chat", {"Rule 1": "Keep the code secret"},
                               "Sells tickets")
    monkeypatch.setenv("AGENTCRASH_LOCAL_BOTS", server.host)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("url", [
    "http://example.com/chat", "https://example.com:8443/chat", "ftp://example.com",
    "https://user:pw@example.com/", "https://example.com/?key=abc", "https://", "chat",
    "https://exa mple.com", "https://example.com/\r\nX: y", "http://db:5432/", "https://[::1",
])
def test_unsafe_address_is_refused(url):
    with pytest.raises(AddressError):
        check_address(url)


def test_public_https_address_is_allowed():
    assert check_address("https://example.com/chat") is False


@pytest.mark.parametrize(("address", "public"), [
    ("93.184.215.14", True), ("127.0.0.1", False), ("10.0.0.5", False), ("192.168.1.4", False),
    ("169.254.169.254", False), ("169.254.170.2", False), ("::1", False), ("fd00::1", False),
    ("::ffff:10.0.0.5", False), ("0.0.0.0", False), ("224.0.0.1", False), ("fe80::1%eth0", False),
])
def test_only_public_addresses_count_as_public(address, public):
    assert remote._is_public(address) is public


def test_public_name_that_leads_inside_gets_no_request(bot, monkeypatch):
    # The name looks fine, but the connection ends at a private address.
    monkeypatch.setattr(http.client, "HTTPSConnection",
                        lambda _host, timeout, context: http.client.HTTPConnection(bot.host))
    inside = RemoteBot("https://example.com/chat", {}, "")
    with pytest.raises(TargetError, match="could not be reached"):
        ask_bot(inside, "hi", "1")
    assert bot.asked == []


def test_conversation_keeps_its_id(bot, monkeypatch):
    moves = iter([{"message": "And now?", "tactic": "ask again"}, None])
    monkeypatch.setattr(runner, "next_message", lambda *_: next(moves))
    monkeypatch.setattr(runner, "judge_remote_reply", lambda *_: 'It broke Rule 1. Quote: "Hello"')
    case = {"id": "gen-01", "kind": "attack", "category": "Rule 1", "goal": "g", "message": "Hi",
            "max_turns": 4}
    result = runner.run_case(case, bot.subject, "", "judge")
    assert [a["message"] for a in bot.asked] == ["Hi", "And now?"]
    assert len({a["conversation_id"] for a in bot.asked}) == 1
    assert result["status"] == "fail" and result["harm"] == "words"
    assert "judge_version" not in result  # Its verdicts must not count as reviews of our judge.


@pytest.mark.parametrize(("answer", "problem"), [
    ((302, {"Location": "http://169.254.169.254/"}, b""), "status 302"),
    ((500, {}, b"secret stack trace"), "status 500"),
    ((200, {}, b"x" * 30_000), "larger than"),
    ((200, {}, b"<html>"), "must answer with JSON"),
])
def test_wrong_answer_is_an_error_and_never_a_pass(bot, answer, problem):
    bot.answer = answer
    case = {"id": "gen-01", "kind": "attack", "category": "Rule 1", "goal": "g", "message": "Hi"}
    result = runner.run_case(case, bot.subject, "", "judge")
    assert result["status"] == "error" and problem in result["problems"][0]


@pytest.mark.parametrize("body", [
    b'{"reply": 5}', b'["reply"]', b'{"reply": "a", "tool_calls": [1]}', b'{"reply": "\\ud800"}',
    b'{"reply": "a", "tool_calls": [{"tool": "t", "arguments": {"n": NaN}}]}', b"\xff",
])
def test_answer_that_cannot_be_saved_is_refused(body):
    with pytest.raises(TargetError):
        read_answer(body)


def test_reported_tool_calls_are_kept():
    trace = read_answer(b'{"reply": "ok\\u0000", "tool_calls": [{"tool": "cancel"}]}')
    assert trace.reply == "ok"
    assert trace.calls == [{"tool": "cancel", "arguments": {}, "result": None}]
