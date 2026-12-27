# RESCUE IQ

RESCUE IQ is an in-progress modular AI delivery recovery application. The repository includes a FastAPI backend, React/Vite operations UI, evaluation contracts, deterministic agent rules, TMS HTTP integration and tests.

## Local startup

```powershell
cd D:\India_OpenAI\dellivery-ndr-rescue
python -m pip install -r requirements.txt
$env:PYTHONPATH="D:\India_OpenAI\dellivery-ndr-rescue"
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

For the frontend development server:

```powershell
cd D:\India_OpenAI\dellivery-ndr-rescue\frontend
npm.cmd install
npm.cmd run dev
```

Production frontend:

```powershell
npm.cmd run build
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

FastAPI serves `frontend/dist` after a build.

## Environment

Copy `.env.example` to `.env` and fill secrets locally. Never print or commit `TMS_API_KEY`, Gemini keys or operator passwords.

## Tests

```powershell
python -m pytest -q
npm.cmd --prefix frontend run build
```

## API

- `GET /api/health`
- `POST /api/eval/conversations`
- `POST /api/eval/conversations/{id}/messages`

Set `ENABLE_EVAL_API=true` for evaluation endpoints. The evaluation API intentionally uses no undocumented authentication; tenant isolation is keyed from the supplied key and conversation state. Live TMS credentials are held in process memory, never returned or logged.

## Feature status

Core implementation and partial TMS integration are present. 49-feature status is maintained in `docs/feature-status.md`. TMS live-key NDR verification and synthetic write-back were executed. Gemini availability was intermittent and is not continuously claimed; no deployed URL or business target is verified.

## AI usage log

See `docs/AI_USAGE_LOG.md`. Gemini is attempted through the REST provider and is clearly labeled; deterministic orchestration remains the stable fallback.
