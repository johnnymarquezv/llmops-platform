# Security policy

Do not open public issues containing credentials, prompts, customer data, exploit payloads, or
deployment details. Report suspected vulnerabilities privately to the repository security
contact configured by the deploying organization.

Include the affected release digest, component, reproduction steps, impact, and any relevant
redacted trace IDs. Do not test against production data or perform tool side effects without
written authorization.

Supported releases are the current production release and its configured rollback target.
Operators should immediately disable the affected model, prompt, route, index, MCP tool, or
feature through its independent kill switch while preserving audit evidence.
