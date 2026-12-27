# RESCUE IQ Architecture

```text
TMS / NDR events
       |
       v
FastAPI + tenant conversation state
       |
       v
Deterministic language/intent agent -> policy/date/slot checks
       |
       v
TMS client -> idempotency / retries / reconciliation
       |
       v
React operations console
```

## Data model

SQLite tables: `conversations` (tenant hash, AWB and state) and `action_ledger` (action, idempotency key, state and payload/result). The local database is ignored.

## Agent state

Conversation states include clarification, proposed action, customer confirmation, TMS execution and verified/rejected/failed outcomes. The current implementation is a deterministic MVP; Gemini remains optional and unverified.

## Safety

Server-side stop/refusal handling, tenant hashing, PII avoiding in logs, explicit confirmation, date/slot restrictions and TMS write idempotency keys. Raw pilot data must remain outside the repository.

## Trade-offs

SQLite enables local development; PostgreSQL is the persistent cloud target. The frontend is served by FastAPI after build. Free-tier cold starts and sleeping services may affect reminders. Voice calling is blocked until an authorized integration is available.
