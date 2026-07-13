import pytest
from llmops_evaluator.engine import EvaluationEngine
from llmops_evaluator.models import (
    AssertionKind,
    AssertionSpec,
    EvaluationCase,
    EvaluationRunRequest,
    EvaluationSuite,
    Observation,
    TargetConfig,
)


class FakeTarget:
    async def run(self, case: EvaluationCase) -> Observation:
        return Observation(
            case_id=case.case_id,
            output="Approval and idempotency protect ticket creation.",
            latency_ms=25,
            cost_usd=0.001,
            contexts=["Ticket creation requires approval and an idempotency key."],
            trace_id="trace-1",
        )


@pytest.mark.asyncio
async def test_evaluation_engine_enforces_quality_latency_and_cost() -> None:
    request = EvaluationRunRequest(
        run_id="run-1",
        suite=EvaluationSuite(
            name="golden",
            version="1",
            cases=[
                EvaluationCase(
                    case_id="approval",
                    input_payload={"query": "How is ticket creation protected?"},
                    reference_answer="Ticket creation requires approval and idempotency.",
                    assertions=[
                        AssertionSpec(type=AssertionKind.CONTAINS, value="approval"),
                        AssertionSpec(type=AssertionKind.MAX_LATENCY_MS, value=100),
                        AssertionSpec(type=AssertionKind.MAX_COST_USD, value=0.01),
                        AssertionSpec(
                            type=AssertionKind.MIN_RAG_SCORE,
                            metric="context_recall",
                            value=0.5,
                        ),
                    ],
                )
            ],
        ),
        target=TargetConfig(endpoint="http://unused"),
        rag_metrics=["context_recall"],
        publish_to_langfuse=False,
    )

    result = await EvaluationEngine(runner=FakeTarget()).evaluate(request)

    assert result.status == "passed"
    assert result.summary.pass_rate == 1
    assert result.summary.average_cost_usd == 0.001
    assert all(metric.score == 1 for metric in result.metrics)
