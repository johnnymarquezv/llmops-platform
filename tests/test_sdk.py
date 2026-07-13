import json

import httpx
from llmops_sdk import LLMOpsClient


def test_sdk_uses_control_plane_contracts() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"ok": True}, headers={"x-request-id": "request-1"})

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http_client:
        client = LLMOpsClient(
            "http://control.test",
            api_key="secret",
            client=http_client,
        )
        client.sync_prompt(
            {
                "name": "assistant-system",
                "version": "abc123",
                "type": "text",
                "labels": ["development"],
                "template": "Be grounded.",
                "model_alias": "assistant-default",
            }
        )
        client.run_evaluation(
            {"name": "golden", "version": "1", "cases": [{"id": "case", "input": {}}]},
            {"endpoint": "http://assistant/v1/responses"},
        )
        client.submit_feedback("trace-1", 1.0, name="correct")

    assert [request.url.path for request in requests] == [
        "/v1/prompts/sync",
        "/v1/evaluations/runs",
        "/v1/feedback",
    ]
    feedback = json.loads(requests[-1].content)
    assert feedback == {
        "trace_id": "trace-1",
        "value": 1.0,
        "score_name": "correct",
        "provenance": {},
    }
    assert requests[0].headers["authorization"] == "Bearer secret"
