# MailFlow Handoff: Phase 2 (frontend, integration, delivery)

Project ID **80** · **AI Automation Engineering 03** · Tracker status **In Progress**
Folder `AI_Automation_projects/03_MailFlow/` · ZIP `AI_Automation_projects/03_MailFlow.zip`

## Implemented

- `frontend/`: React 19 + TypeScript, plain CSS, esbuild. Nine screens, live API client, separate
  labelled demo mode, role-aware controls, prebuilt `dist/`.
- Integration with the Phase 1 routes as written; `mailflow/`, `migrations/`, `config/`, `samples/`
  and `tests/` are unchanged. Only `.gitignore`, `.dockerignore`, README and this file were edited.
- Rules editing is a local draft with export, because the API is read-only for rules.

## Verified

Backend 129 passed, 2 skipped (with PostgreSQL 16; 128/3 without) · Ruff clean · frontend 20/20
unit/contract tests · strict TS check with a stand-in React shim · esbuild bundle · 16/16 Chromium
flows against `frontend/e2e/standin_server.py` (real routes and service, FastAPI replaced).

## Not verified (blocks "Completed")

1. FastAPI app and `/openapi.json`; `tests/test_api.py`.
2. SQLAlchemy repository, Alembic, persistence; `tests/test_db_repository.py`.
3. Frontend against that real API (CORS, validation error shapes).
4. `npm install`, type check with real React types, TypeScript lint.
5. Celery/Redis, Docker build/run, live mail providers and LLM.

## Next steps, where packages are available

Install `requirements-dev.txt`, migrate PostgreSQL, run `pytest` with
`MAILFLOW_TEST_DATABASE_URL`, start the API, serve `frontend/dist` on port 5173 and repeat the
flows against it; then `npm install && npm run typecheck && npm test` in `frontend/`. Generate
types from `/openapi.json` and add missing response models. Consider endpoints for rule writes and
configuration status.

## Entry points

`mailflow/core/service.py` · `mailflow/api/routes.py` · `frontend/src/App.tsx` ·
`frontend/src/api/client.ts` · `frontend/src/demo/demoApi.ts` · README for setup and the API gaps.
