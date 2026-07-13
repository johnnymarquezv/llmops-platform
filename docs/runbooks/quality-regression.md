# Quality regression

Use when golden, adversarial, RAG, human-review, or production quality signals fall below the
released threshold.

## Contain

1. Open an incident and record release digest, model alias, prompt version, corpus snapshot, tool
   versions, first bad time, tenant scope, and failing case IDs.
2. Pause production promotions and corpus/prompt/model alias changes.
3. If user harm is plausible, route to a previously approved release or disable the affected
   feature. Do not loosen a threshold during the incident.
4. Preserve redacted examples, evaluation artifacts, Langfuse trace IDs, and provider request IDs.

## Diagnose

1. Re-run only the failing immutable suite against the current release with caching disabled and a
   budget-limited key.
2. Compare with the last good release one variable at a time: image, model revision and
   parameters, prompt, corpus, parser/chunker, embedding, Qdrant snapshot, tool schema, and policy.
3. Separate deterministic failures from judge variance. Review a representative blinded sample.
4. Check provider notices, fallback rate, truncation, latency, retrieval recall, empty context,
   tool errors, and content-filter changes.
5. Verify the served digest and model route match the signed manifest; drift is a rollback event.

## Recover

Choose one reviewed action:

- rollback the complete release;
- pin the last good model route;
- restore the last good corpus and Qdrant snapshot;
- disable the failing tool or retrieval path;
- issue a new prompt, policy, or application candidate.

Run the required golden, adversarial, leakage, latency, and cost suites. Publish a new signed
release; never replace evidence on the old release.

## Close

Observe one normal traffic window, confirm quality and safety metrics recovered, resume promotions,
and record root cause, affected requests, false-negative gap, new regression case, and owner.
