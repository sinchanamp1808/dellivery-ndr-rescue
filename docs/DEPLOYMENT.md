# Free-First Deployment

The application is designed to serve compiled React and the FastAPI API from one public URL.

## Neon

1. Create a free Neon project/database.
2. Copy the pooled PostgreSQL connection string.
3. Convert `postgresql://...` to the exact `DATABASE_URL` value expected by the host.

## Render

1. Create a free Render account and connect this repository.
2. Create a Python Web Service.
3. Build command:
   `python -m pip install -r requirements.txt && cd frontend && npm install && npm run build`
4. Start command:
   `python -m uvicorn backend.app:app --host 0.0.0.0 --port $PORT`
5. Health check:
   `/api/health`

Render environment variables:

| Name | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | Yes | Neon PostgreSQL URL |
| `TMS_API_KEY` | For live local app operations | Server-side tenant/default key; evaluator may supply a key per official evaluation request |
| `TMS_BASE_URL` | Yes | TMS base URL |
| `GEMINI_API_KEY` | Optional | Gemini provider key |
| `GEMINI_MODEL` | Optional | Default `gemini-flash-latest` |
| `ENABLE_EVAL_API` | Yes | `true` |
| `APP_SECRET` | Yes | Credential encryption/signing secret |
| `OPERATOR_API_KEY` | Yes | Operator dashboard key |
| `REMINDER_INTERVAL_MINUTES` | Optional | Reminder scheduling interval |

Do not set secrets in `render.yaml` `value` fields or commit them. Neon/Render account setup and billing activation are not performed here.

Free Render services may cold-start/sleep and free PostgreSQL limits may apply. Reminder workers require a persistent process and should be treated as limited on sleeping free tiers.
