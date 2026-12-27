# 49-Feature Status

Status key: Working = implemented and tested locally; Partial = implemented but credentials/live verification or breadth incomplete; Blocked = cannot complete without external authorized integration.

## Live integration snapshot

- TMS key: configured locally and live NDR lookup succeeded (HTTP 200). Synthetic create and official-contract reschedule write-back checks succeeded.
- Gemini key: configured locally. `gemini-2.0-flash` is unavailable (404). `gemini-flash-latest` has produced a successful REST response during one check, but later/ provider checks returned HTTP 503; live LLM understanding is therefore not reported as continuously verified.
- Voice: Blocked; no authorized outbound integration configured/succeeded.

## Final-state audit additions

- Stateful reschedule follow-ups: implemented and regression-tested for date/slot responses following an agent clarification.
- Relative dates: implemented for tomorrow/today and weekday expressions using Asia/Kolkata.
- Gemini PII handling: customer phone, email and 6-digit pincodes are masked before external prompts.
- Frontend: production UI restyled as a responsive enterprise control centre; operator key control is masked.
- PostgreSQL: Neon-compatible store exists; local test environment may fall back to SQLite when Neon/DNS is unavailable.
- Offline 300-conversation pipeline harness: 300/300 action matches in repeated runs; measured as deterministic fallback only, not live Gemini or TMS.

## M1–M6 implementation snapshot

- M1: discovery document is concise and within the two-page limit; TMS live and synthetic checks are recorded.
- M2: live TMS pagination/rate-limit/retry/idempotency code implemented; live state verification performed for synthetic writes.
- M3: all nine outcome categories and native-script replies are implemented behind deterministic policy/fallback.
- M4: operations live NDR, shipment, timeline, takeover and conversation routes implemented.
- M5: automated quality and offline harness endpoint implemented; no accuracy score claimed.
- M6: PII masking and secret-safe public operations routes implemented; voice remains blocked.

| Feature | Status | Notes |
|---|---|---|
| A1 English/Hindi/Hinglish/Tamil | Partial | Language detection/replies are limited; native scripts present. |
| A2 Dynamic language switching | Partial | Detects per message, no persistent preference UI. |
| A3 Multi-intent understanding | Partial | Basic intent extraction. |
| A5 Minimum-interaction resolution | Partial | Clarification-focused MVP. |
| A6 Conversation memory | Working | Persistent SQLite conversation state. |
| A7 Intelligent clarification | Working | Missing date/slot/address prompts. |
| A9 Native Hindi/Tamil replies | Partial | Native Hindi present; Tamil replies limited. |
| A10 Automated reminder | Not Implemented | No durable scheduler. |
| A11 Outbound voice fallback | Blocked | No authorized voice integration. |
| A12 Brand-specific tone/actions/languages | Not Implemented |
| F9 Adaptive contact strategy | Not Implemented |
| A4 Adaptive recovery strategy | Not Implemented |
| B1 Explainable RTO risk | Not Implemented |
| B2 Priority scoring | Not Implemented |
| B4 Recommendation engine | Not Implemented |
| B5 Cost-aware planning | Not Implemented |
| B6 Strategy comparison | Not Implemented |
| C1 Conversation-to-Action Compiler | Partial | Basic intent-to-action mapping. |
| F1 Dependency graph | Not Implemented |
| F2 Intent evolution | Partial | Conversation data persists but plan invalidation is incomplete. |
| C2 Multi-action execution | Partial | Individual action methods. |
| C3 Consent verification | Partial | Confirmation gate for reattempt. |
| C4 Deterministic policy | Partial | Date/slot/refusal/STOP rules. |
| C5 Idempotent write-back | Partial | Idempotency headers/ledger, persistence breadth incomplete. |
| C6 Self-healing TMS | Partial | 429/500 retry client. |
| C7 Reconciliation | Partial | Client methods present, not authoritative verification in all flows. |
| C8 Partial failure recovery | Not Implemented |
| C9 Pincode validation | Not Implemented |
| C10 Pincode serviceability | Partial | TMS method present, no agent gate. |
| F12 Safety ledger | Partial | SQLite action ledger implemented. |
| C11 Human takeover | Not Implemented |
| D1 Operations dashboard | Partial | Live-data empty states UI. |
| D2 Shipment timeline | Not Implemented |
| D3 Priority queue | Not Implemented |
| D9 AI decision audit | Not Implemented |
| F3 Evidence-linked decisions | Not Implemented |
| F5 Human intervention copilot | Not Implemented |
| B7 Root cause analysis | Not Implemented |
| B8 Preventive recommendations | Not Implemented |
| D5 Cost per rescued shipment | Not Implemented |
| D6 Regional failure analysis | Not Implemented |
| D8 Resolution analytics | Not Implemented |
| D10 Operational recommendations | Not Implemented |
| E1 PII masking | Partial | External data handling design incomplete. |
| E2 STOP opt-out | Partial | TMS opt-out flow, tests incomplete. |
| E3 Guardrails | Partial | Restricted requests and explicit confirm gates. |
| E6 AI testing interface | Partial | Frontend lab shell. |
| E7 300-conversation harness | Not Implemented |
| E8 Baseline comparison | Not Implemented |
