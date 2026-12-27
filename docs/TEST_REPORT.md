# Test Report

Executed locally:

- Backend pytest: 7 passed.
- Frontend production build: succeeded.
- Complete suite: 15 passed.
- Final stateful suite: 17 passed.
- Pipeline harness reruns: 300/300 deterministic action matches in repeated runs (100.0%; offline, no Gemini/live-TMS claim).
- State regression: reschedule clarification followed by date/slot response returned a confirmed action rather than off-topic redirection.
- Relative date/slot checks: tomorrow/today/weekday and Hinglish/English slot expressions covered.
- Offline 300-conversation harness: 127/300 deterministic action matches (0.4233); 55/55 pincode matches; address-line and landmark field matches are partial. No Gemini/live-TMS/accuracy claim.
- Synthetic address: explicit fields were clarified and confirmed; authoritative TMS address verified as `line1=12, Test Lane`, landmark Station, city Mumbai, pincode 400013.
- Integrated local server: `/api/health` 200, frontend `/` 200, live `/api/ndr` 200.
- Expanded mandatory suite: 13 passed.
- End-to-end local route smoke: health, frontend, NDR and operations metrics 200.
- TMS: configured-key live NDR lookup 200.
- Synthetic TMS: create 201; official create/message contracts 200.
- Authoritative synthetic state: reattempt changed status to `REATTEMPT_SCHEDULED` and next attempt date/slot; prepaid changed COD to `PREPAID_PENDING`; RTO changed status to `RTO_CONFIRMED`; STOP changed `opted_out` false to true.
- Address: on a shipment with serviceable 400013, authoritative shipment address updated to line1 `Corrected address supplied by customer`, pincode 400013.
- Gemini: configured-key probe; configured model 404, fallback intermittently 503/one prior success; live understanding not continuously verified.

Tests cover health contract, language/intents, date/slot validation and evaluation API shape.

## Limitations

Several retry/lost-response, address/prepaid/RTO/STOP and multi-conversation scenarios require further tenant fixtures and continuous provider availability. No accuracy score is claimed.
