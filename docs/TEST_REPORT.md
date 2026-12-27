# Test Report

Executed locally:

- Backend pytest: 7 passed.
- Frontend production build: succeeded.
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
