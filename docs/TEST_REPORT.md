# Test Report

Executed locally:

- Backend pytest: 4 passed, 1 dependency deprecation warning.
- Frontend production build: succeeded.

Tests cover health contract, language/intents, date/slot validation and evaluation API shape.

## Limitations

Live TMS calls were not executed because a supplied live key was not available to the implementation process. Retries, lost-response reconciliation and several safety scenarios are implemented only partially and require tenant credentials and sandbox shipment fixtures.
