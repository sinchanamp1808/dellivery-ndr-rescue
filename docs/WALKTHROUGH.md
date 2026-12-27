# Walkthrough

Explain the architecture in four stages: TMS events enter FastAPI; deterministic agent/plan logic proposes actions; policy and consent checks gate writes; and the TMS client applies idempotency and reconciles state.

Code decisions: modular monolith, FastAPI, SQLite MVP, React operations UI and no gold-answer runtime shortcuts. Safety decisions: tenant-separated state, server-side policy, confirmation, STOP handling and PII-safe logs.

Walkthrough should explicitly distinguish scheduled reattempts from confirmed deliveries and list only measured outcomes.
