# Contributing

1. Install the workspace with `make sync`.
2. Keep code, prompts, policies, schemas, evaluation cases, and release examples reviewable in
   Git.
3. Run `make check` before opening a pull request.
4. Add regression cases for every corrected model, retrieval, policy, or tool failure.
5. Never use production data, provider keys, or cluster credentials in pull-request jobs.

Changes to providers, prompts, corpora, indexes, tools, policies, evaluators, or model revisions
must update the compound release inputs and trigger their affected evaluation suites. Generated
artifacts are promoted by immutable digest rather than rebuilt in each environment.
