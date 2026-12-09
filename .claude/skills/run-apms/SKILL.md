---
name: run-apms
description: How to start, seed, test, and sign in to APMS locally (Docker Compose Postgres + FastAPI + Vite web). Use when asked to run the app, run the tests, reproduce a bug in the real app, or check a change end to end.
---

# Run APMS Locally

## Full stack (Docker)
```bash
docker compose up --build        # postgres:5432, redis:6379, api:8000, worker, web:5173
```
The `api` container runs `alembic upgrade head`, then `python -m app.seed`, then uvicorn. The `worker` container runs one Celery worker with beat; it calls the shift-cutoff rollup every 15 minutes. Do not start a second beat.

## Backend only (faster loop)
```bash
docker compose up -d postgres redis
cd backend
pip install -e ".[dev]"
export DATABASE_URL_MIGRATE=postgresql+asyncpg://apms:apms@localhost:5432/apms   # superuser, migrations only
export DATABASE_URL=postgresql+asyncpg://apms_app:apms_app@localhost:5432/apms   # app role, cannot bypass RLS
export JWT_SECRET=dev-only-jwt-secret-minimum-32-bytes-long
alembic upgrade head && python -m app.seed
uvicorn app.main:app --reload --port 8000     # API docs at http://localhost:8000/docs
```
On Windows PowerShell use `$env:NAME = "value"` instead of `export`.

## Frontend only
```bash
cd frontend && npm install && npm run dev     # http://localhost:5173
npm run build                                  # type-check + build (what CI runs)
```

## Tests (same as CI)
```bash
cd backend && pytest -v                        # needs Postgres + the env vars above, migrated and seeded
pytest tests/test_rls.py -v                    # single file
```

## Seeded sign-ins
- `admin@northmill.example` / `ChangeMe-Admin-1` — all permission keys
- `supervisor@northmill.example` / `ChangeMe-Supervisor-1` — branch read/update only
- `admin@southmill.example` / `ChangeMe-Admin-1` — other tenant; must not see North Mill data (quick RLS check)

## Gotchas
- Always connect the app as `apms_app`; running app code as the `apms` superuser hides RLS bugs.
- If a migration fails half-way, `docker compose down -v` resets the database volume.
