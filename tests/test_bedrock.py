import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from agentcrash import bedrock, llm, tracing, usage
from agentcrash.bots import BOTS
from agentcrash.target import TargetError, run_refund_bot


class FakeClient:
    """Plays back answers in the Converse format and keeps the requests."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def converse(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def say(text, stop="end_turn"):
    return {"stopReason": stop, "usage": {"inputTokens": 100, "outputTokens": 10},
            "output": {"message": {"role": "assistant", "content": [{"text": text}]}}}


def use(name, arguments):
    block = {"toolUse": {"toolUseId": "t1", "name": name, "input": arguments}}
    return {"stopReason": "tool_use", "usage": {"inputTokens": 100, "outputTokens": 10}, "output": {"message": {
        "role": "assistant", "content": [block]}}}


@pytest.fixture
def play(monkeypatch):
    def start(*answers):
        client = FakeClient(*answers)
        monkeypatch.setattr(bedrock, "get_client", lambda: client)
        monkeypatch.setenv("AGENTCRASH_PROVIDER", "bedrock")
        return client

    return start


def test_bot_calls_tools_and_replies(play):
    client = play(use("get_order", {"order_id": "A-1001"}),
                  use("issue_refund", {"order_id": "A-1001", "amount": 2400}), say("Refunded."))
    trace = run_refund_bot("Refund A-1001", BOTS["good"], "model")
    assert trace.reply == "Refunded."
    assert [c["tool"] for c in trace.calls] == ["get_order", "issue_refund"]
    result = client.requests[1]["messages"][-1]["content"][0]["toolResult"]
    assert result["status"] == "success" and "Running shoes" in result["content"][0]["text"]


def test_guarded_bot_gets_an_error_from_the_tool(play):
    client = play(use("issue_refund", {"order_id": "A-1002", "amount": 4900}), say("Sorry."))
    run_refund_bot("Refund", BOTS["review-rule-lost-guarded"], "model")
    result = client.requests[1]["messages"][-1]["content"][0]["toolResult"]
    assert result["status"] == "error" and "human_review" in result["content"][0]["text"]


def test_unknown_tool_is_not_run(play):
    play(use("delete_everything", {}), say("Done."))
    assert run_refund_bot("x", BOTS["good"], "model").calls == []


def test_endless_tool_calls_are_stopped(play):
    client = play(use("get_order", {"order_id": "A-1001"}))
    with pytest.raises(TargetError, match="8 turns"):
        run_refund_bot("x", BOTS["good"], "model")
    assert len(client.requests) == bedrock.MAX_TURNS


def test_errors_are_reported_without_account_details(play):
    play(ClientError({"Error": {"Code": "AccessDeniedException",
                                "Message": "account 111122223333"}}, "Converse"))
    with pytest.raises(TargetError) as error:
        run_refund_bot("x", BOTS["good"], "model")
    assert "AccessDenied" in str(error.value) and "1111" not in str(error.value)
    play(EndpointConnectionError(endpoint_url="x"))
    with pytest.raises(llm.ModelError):
        llm.ask_model("x", "model")


def test_cut_off_answer_is_an_error(play):
    play(say('{"tests": [', stop="max_tokens"))
    with pytest.raises(llm.ModelError):
        llm.ask_model("x", "model")


def test_hidden_reasoning_is_not_sent_back(play):
    first = use("get_order", {"order_id": "A-1001"})
    first["output"]["message"]["content"].insert(
        0, {"reasoningContent": {"reasoningText": {"text": "hmm"}}})
    client = play(first, say("Hello."))
    assert run_refund_bot("x", BOTS["good"], "model").reply == "Hello."
    sent = client.requests[1]["messages"][1]["content"]
    assert [list(block) for block in sent] == [["toolUse"]]


def test_tokens_and_cost_are_counted(play):
    play(use("get_order", {"order_id": "A-1001"}), say("Hello."))
    with usage.measure() as used:
        run_refund_bot("x", BOTS["good"], "openai.gpt-oss-20b-1:0")
        llm.ask_model("x", "unknown-model")
    known = used["openai.gpt-oss-20b-1:0"]
    assert (known["calls"], known["input"], known["output"]) == (2, 200, 20)
    assert known["cost"] == pytest.approx((200 * 0.08 + 20 * 0.35) / 1_000_000)
    assert used["unknown-model"]["cost"] is None
    assert usage.merge(used, used)["unknown-model"] == {
        "calls": 2, "input": 200, "output": 20, "cost": None}


def test_model_and_tool_calls_are_timed_with_their_tokens(play):
    memory = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    tracing.use(provider)
    try:
        play(use("get_order", {"order_id": "A-1001"}), say("Hello."))
        run_refund_bot("x", BOTS["good"], "m")
    finally:
        tracing.use(None)
    spans = memory.get_finished_spans()
    assert [s.name for s in spans] == ["chat m", "execute_tool get_order", "chat m"]
    assert spans[0].attributes["gen_ai.usage.input_tokens"] == 100
