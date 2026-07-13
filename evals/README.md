# Evaluation assets

- `suites/` contains deterministic golden and adversarial release gates.
- `promptfoo/` exercises the deployed assistant over its HTTP contract.
- `ragas/` defines retrieval-quality metrics.
- `garak/` defines model and application security probes.
- `schemas/` contains machine-checkable evidence formats.

Ragas and Garak intentionally use isolated dependency extras because their
current `datasets` and OpenAI client requirements conflict:

```bash
uv run --package llmops-evaluator --extra ragas python -c "import ragas"
uv run --package llmops-evaluator --extra garak python -c "import garak"
```

This mirrors production, where quality and adversarial scans run in separate
Argo workflow containers and publish evidence into the same release record.
