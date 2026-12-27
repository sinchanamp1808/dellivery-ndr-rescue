# Test Report

Executed locally:

- Backend pytest: 7 passed.
- Frontend production build: succeeded.
- Integrated local server: `/api/health` 200, frontend `/` 200, live `/api/ndr` 200.
- TMS: configured-key live NDR lookup 200.
- Synthetic TMS: create 201; official create/message contracts 200; reschedule confirmation and authoritative shipment lookup succeeded.
- Gemini: configured-key probe; configured model 404, fallback intermittently 503/one prior success; live understanding not continuously verified.

Tests cover health contract, language/intents, date/slot validation and evaluation API shape.

## Limitations

Several retry/lost-response, address/prepaid/RTO/STOP and multi-conversation scenarios require further tenant fixtures and continuous provider availability. No accuracy score is claimed.
