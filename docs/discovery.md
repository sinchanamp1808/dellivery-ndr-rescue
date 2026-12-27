# Discovery

## Users and process

RESCUE IQ targets delivery operations teams and customers who receive NDR notifications. Current manual recovery relies on contact attempts, address/slot clarification and TMS updates; the target is a multilingual assistant that produces structured plans and audited writes.

## Success metrics

Mandatory targets remain hypotheses: RTO below 24%, reattempt success above 70%, median resolution below two hours and recovery expenditure below ₹10 per rescued shipment. These are not reported as achieved without measured evidence.

## Scope

NDR ingestion, multilingual conversation, deterministic recovery planning, policy checks, idempotent TMS writes, operations UI and evaluation tooling.

## Non-scope

Removed features: sentiment analysis, digital twin, financial simulator and incident replay. F10 proactive prevention remains deferred. Voice calling is out of the MVP unless an authorized, free integration is available.

## Risks

PII exposure, stale shipment state, duplicate writes, evaluator credential handling, free-tier cold starts and unverified AI providers. Mitigations include masked external payloads, idempotency, reconciliation, tenant keys, ignored local databases and clearly labeled fallbacks.
