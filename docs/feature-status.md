# Current 49-feature audit

Implemented means a local capability exists, not that all real-world cases or external integrations have been validated. Partial means scope, provider, data or production validation remains incomplete. Latest release: 23 local tests passed; frontend production build succeeded.

| Feature | Status | Current scope |
|---|---|---|
| A1 English/Hindi/Hinglish/Tamil | Partial | Four languages supported; limited coverage of free-form conversations. |
| A2 Dynamic language switching | Implemented | Automatic detection; explicit persistent language preference. |
| A3 Multi-intent understanding | Partial | Explicit combined requests; ambiguous and negative combinations require clarification. |
| A5 Minimum-interaction resolution | Partial | Context-aware clarification; interaction optimization not measured. |
| A6 Conversation memory | Implemented | Persistent conversation state. |
| A7 Intelligent clarification | Implemented | Date/slot and address missing-field prompts. |
| A9 Native Hindi/Tamil replies | Partial | Native Hindi and Tamil replies; not every response translated. |
| A10 Automated reminder | Partial | Persistent one-reminder sweep then escalation; chat inbox only, external scheduler required during sleep. |
| A11 Outbound voice fallback | Partial | Authorized Twilio test call adapter and status; no customer auto-dial or live test. |
| A12 Brand-specific tone/actions/languages | Partial | Brand initial language, English tone, reminder interval, action permissions. |
| F9 Adaptive contact strategy | Partial | Reason-adaptive suggestions, no calibrated channel optimization. |
| A4 Adaptive recovery strategy | Implemented | Reason-driven recovery recommendations. |
| B1 Explainable RTO risk | Partial | Explainable heuristic risk, not calibrated machine learning. |
| B2 Priority scoring | Implemented | Evidence-scored priority queue. |
| B4 Recommendation engine | Implemented | Reason and brand policy recommendations. |
| B5 Cost-aware planning | Implemented | Configurable scenario costs, not measured savings. |
| B6 Strategy comparison | Implemented | Chat, human and RTO scenario comparison. |
| C1 Conversation-to-Action Compiler | Partial | Explicit action compiler plus traditional single-action workflows. |
| F1 Dependency graph | Implemented | Ordered dependency plan for supported explicit combined requests. |
| F2 Intent evolution | Partial | New request invalidates pending plan; not a complete natural language state machine. |
| C2 Multi-action execution | Partial | Confirmed payment/address/reschedule plan with verified predecessors; limited compound intent coverage. |
| C3 Consent verification | Implemented | Confirmation for combined changes and high-impact actions; explicit schedule requests. |
| C4 Deterministic policy | Implemented | Local deterministic policy gates. |
| C5 Idempotent write-back | Implemented | Persistent stable idempotency keys; mocked verification, live benchmark available. |
| C6 Self-healing TMS | Partial | Rate limit, backoff and retry; external outages remain possible. |
| C7 Reconciliation | Partial | Read-back during write and retry; not exhaustive reconciliation. |
| C8 Partial failure recovery | Implemented | Partial plan resumes unfinished steps; duplicate prevention tested locally. |
| C9 Pincode validation | Implemented | Six-digit format checks and TMS validity. |
| C10 Pincode serviceability | Implemented | TMS serviceability gate before address write; live credentials required. |
| F12 Safety ledger | Implemented | Tenant-scoped action ledger and state. |
| C11 Human takeover | Implemented | Persistent human takeover and resume. |
| D1 Operations dashboard | Implemented | Operations dashboard and paginated TMS queue. |
| D2 Shipment timeline | Implemented | Shipment timeline. |
| D3 Priority queue | Implemented | Priority queue. |
| D9 AI decision audit | Implemented | Decision audit. |
| F3 Evidence-linked decisions | Implemented | Risk evidence and plan factors. |
| F5 Human intervention copilot | Implemented | Operator script and strategy recommendations. |
| B7 Root cause analysis | Partial | Aggregated reason associations; not causal inference. |
| B8 Preventive recommendations | Implemented | Preventive recommendations derived from exception reasons. |
| D5 Cost per rescued shipment | Partial | Delivered TMS state and operator-entered cost; not causal rescue attribution. |
| D6 Regional failure analysis | Implemented | Regional reason distributions where source data has region. |
| D8 Resolution analytics | Partial | Resolution counts, duration median and funnel; no full cohort outcome measurement. |
| D10 Operational recommendations | Implemented | Operational recommendations. |
| E1 PII masking | Partial | AI receives allowlisted tokens only; operational data still requires secure hosting. |
| E2 STOP opt-out | Implemented | Persisted local STOP, TMS optout attempt, blocks automated and operator chat. |
| E3 Guardrails | Implemented | Refund/discount refusal, consent, scope and validation. |
| E6 AI testing interface | Implemented | Quality Lab offline results and user-triggered live probes. |
| E7 300-conversation harness | Partial | 300 development examples offline; live held-out benchmark remains unavailable. |
| E8 Baseline comparison | Partial | Majority-class baseline and supplied pilot business targets; measured business baseline comparison pending. |

## Live verification
The local build used mock providers for tests. The private development dataset evaluates classification only (300/300); same-dataset majority reference is 97/300. AI Quality Lab supports live read-only provider probes and an explicitly confirmed single synthetic write. Actual Twilio calls require authorized credentials/test destination. External chat delivery and automatic customer voice fallback are not implemented; no business recovery rate is fabricated. Hosting and database uptime must be verified separately.
