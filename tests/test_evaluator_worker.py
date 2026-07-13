from typing import Any

from llmops_evaluator import worker


class _Task:
    state: str | None = None
    meta: dict[str, Any] | None = None

    def update_state(self, *, state: str, meta: dict[str, Any]) -> None:
        self.state = state
        self.meta = meta


class _Result:
    def model_dump(self, *, mode: str) -> dict[str, Any]:
        assert mode == "json"
        return {"run_id": "worker-test", "passed": True}


class _Engine:
    def __init__(self, *, publisher: Any) -> None:
        self.publisher = publisher

    async def evaluate(self, request: Any) -> _Result:
        assert request.run_id == "worker-test"
        return _Result()


def test_worker_validates_payload_and_reports_started(monkeypatch) -> None:
    monkeypatch.setattr(worker, "EvaluationEngine", _Engine)
    task = _Task()

    result = worker._run_evaluation(
        task,
        {
            "run_id": "worker-test",
            "suite": {
                "name": "smoke",
                "version": "1",
                "cases": [{"case_id": "one", "input_payload": {"query": "hello"}}],
            },
            "target": {"endpoint": "http://assistant/v1/responses"},
            "publish_to_langfuse": False,
        },
    )

    assert result == {"run_id": "worker-test", "passed": True}
    assert task.state == "STARTED"
    assert task.meta == {"run_id": "worker-test", "suite": "smoke", "total_cases": 1}
