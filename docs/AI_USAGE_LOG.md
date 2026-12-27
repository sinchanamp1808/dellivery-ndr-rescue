# AI Usage Log

Gemini credentials are loaded locally. The configured `gemini-2.0-flash` model returned 404 and `gemini-flash-latest` has returned both success and transient 503 responses. Live LLM understanding is implemented behind a provider with fallback, but is not claimed continuously verified. Deterministic heuristics provide the current stable fallback. Gold outcomes are not used at runtime.

The 300-conversation harness is an offline deterministic run against the supplied pack. It does not claim Gemini or live-TMS accuracy.

Copilot/AI assistance was used to scaffold and implement repository code. Human review and live integration tests remain necessary. No raw customer data or secrets are intentionally included.
