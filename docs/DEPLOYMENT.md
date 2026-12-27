# Free-First Deployment

## Render

1. Create a Render Web Service from this repository.
2. Set build command `python -m pip install -r requirements.txt && cd frontend && npm install && npm run build`.
3. Set start command `python -m uvicorn backend.app:app --host 0.0.0.0 --port $PORT`.
4. Add environment variables from `.env.example`, using persistent storage or PostgreSQL for state.
5. Set `ENABLE_EVAL_API=true`.

SQLite is local-only and ephemeral on common free hosts. Neon/PostgreSQL support is planned and was not verified. Free services may sleep and lose in-memory process state.

## Checklist

- Render account authorization and repository connection.
- Neon/PostgreSQL provisioning and `DATABASE_URL`.
- TMS sandbox API key.
- Persistent reminder scheduler.
- Public HTTPS URL and evaluator URL.
