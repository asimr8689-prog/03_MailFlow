# MailFlow: AI Email Automation Platform

Category: **AI Automation Engineering 03** · Python backend and automation engine, React + TypeScript dashboard

Status: **In Progress** (FastAPI, database persistence and live providers have not been run).

MailFlow ingests email, classifies it, extracts facts, routes it, schedules follow-ups and drafts
replies that a human must approve before anything is sent. It runs offline with a rule-based mock
AI provider and a dry-run sender.

## Features

| Screen | What it does | Data source |
|---|---|---|
| Dashboard | Volume, categories, priorities, queues, pending approvals, audit activity (admin), recent email | `/analytics`, `/drafts`, `/queues`, `/audit`, `/emails` |
| Inbox | List, browser-side search, category/priority/status/queue/needs-human filters, detail, `.eml` and sample import, reprocess, new draft | `/emails…` |
| AI Analysis | Classification, priority, sentiment, intent, entities, tasks, deadlines, meeting request, summary, mock/fallback labels | `/emails/{id}` |
| Automation Rules | View server rules; create, edit, reorder, enable/disable in a **local draft**; export `rules.json` | `/rules` (read only) |
| Reply Drafts | Review, revise, cancel | `/drafts…` |
| Approval Center | Approve, reject or revise; separate confirmed send; resolve uncertain sends (admin) | `/drafts…` |
| Follow-up Tasks | Detected tasks, reminders, deadlines; create, complete, cancel, sweep | `/follow-ups…` |
| Analytics | Charts, approval rate, processing time, AI usage and cost | `/analytics` |
| Settings | Connection, role, observed AI calls, default draft tone; names (never values) of server variables | `/me`, `/health`, `/analytics` |

Controls are hidden by role; the server still enforces every permission. Email content is shown
as plain text. Nothing is sent automatically and no request is retried automatically.

## Architecture and folders

```
browser (React) --X-API-Key, JSON--> FastAPI (mailflow/api) --> MailFlowService (mailflow/core)
                                                                  --> repository: PostgreSQL or memory
```

| Path | Content |
|---|---|
| `mailflow/` | `core` (standard library only), `api`, `db`, `worker` |
| `config/`, `samples/`, `migrations/`, `tests/` | Rules, synthetic email, schema, backend tests |
| `frontend/src/api/` | Typed client for the real routes (`client.ts`, `types.ts`) |
| `frontend/src/demo/` | Demo client and snapshot, kept apart from API code |
| `frontend/src/{pages,components,lib}/` | Screens, reusable UI, framework-free logic |
| `frontend/{tests,e2e,typecheck,scripts}/` | Unit tests, browser flows, offline type shim, snapshot generator |
| `frontend/dist/` | Prebuilt bundle |
| `docs/screenshots/` | Captured from the bundle (see below) |

## Frontend setup

The prebuilt bundle needs only Python to serve it:

```bash
python -m http.server 5173 --bind 127.0.0.1 --directory frontend/dist
```

Open <http://localhost:5173> (the API's default CORS origin; `127.0.0.1:5173` is a different
origin). Connecting to live data also needs the API running (see "Full API setup") and a key.

To rebuild (from `frontend/`, with the packages in `package.json`): `npm run build`, `npm test`,
`npm run typecheck`. This build uses esbuild; Vite and Tailwind, suggested in the Phase 1
handoff, were not used (Vite was unavailable; styling is plain CSS). `API_URL=… npm run build`
changes the default API address. Where packages are installed globally instead, set `NODE_PATH`
and `ESBUILD_PATH` for the build.

## Demo mode and sample data

- **Demo mode** (button on the sign-in screen) uses `frontend/src/demo/snapshot.json`: real output
  of the Python engine with the mock AI on the seven files in `samples/`. A permanent **DEMO DATA**
  banner is shown. It contacts no server. Actions are simulated in memory; importing, drafting and
  reprocessing are disabled; the draft safety review is not re-run after demo edits. It is never
  used as a silent fallback when the live API fails.
- Regenerate with `python frontend/scripts/generate_demo_snapshot.py` (needs Pydantic).
- **Live samples:** an admin can use "Import synthetic samples" in the Inbox.

## API integration

Base URL is entered at sign-in; the key is sent as `X-API-Key` and kept in `sessionStorage` for
that tab only. Plain `http` is accepted only for localhost. Types in `api/types.ts` are
hand-written from the Python source (OpenAPI could not be generated) and a contract test compares
enums, record fields, roles, channels and routes with that source. `POST /emails/ingest` (JSON) is
the one route with no screen.

### Gaps in the API, and what the UI does

| Gap | UI behaviour |
|---|---|
| No endpoint to write rules or store an enabled flag | Local draft plus export; replace `config/rules.json` and restart. Disabled rules are omitted |
| No configuration/provider status endpoint | "Not reported by API"; the send dialog warns that the sender is unknown |
| No text search | Search runs in the browser over at most 1,000 loaded emails |
| Several responses have no response model | Types are maintained by hand |
| `/audit` needs the admin role | Other roles see recent email instead |

## Screenshots

Taken from the built bundle against the test stand-in server (not FastAPI) with synthetic data.

![Dashboard](docs/screenshots/dashboard.png)
![Inbox](docs/screenshots/inbox.png)
![Approval Center](docs/screenshots/approvals.png)
![Automation Rules](docs/screenshots/rules.png)
![Demo mode](docs/screenshots/demo-dashboard.png)

## Verification status

| Check | Result |
|---|---|
| Backend `pytest` | 128 passed, 3 skipped; with PostgreSQL 16 via `MAILFLOW_TEST_PSQL`: 129 passed, 2 skipped |
| Ruff lint and format (all Python) | Clean |
| `python -m mailflow.demo` | Ran |
| Frontend unit and contract tests (`tsx --test`) | 20/20 passed |
| TypeScript strict check **with a stand-in React shim** (`tsconfig.offline.json`) | Passed, including unused-symbol checks; element props are not checked |
| esbuild production bundle (React 19.2) | Built |
| Browser flows, headless Chromium (`e2e/flows.py`) | 16/16 passed against the **stand-in server** |
| ESLint | `build.mjs` only |
| `docker compose config` | Resolves |

The stand-in (`frontend/e2e/standin_server.py`) runs the real `routes.py`, `schemas.py` and
service with an in-memory store, replacing FastAPI itself. It supports the UI-to-service contract;
it does not prove the FastAPI application works.

**Not run:** the FastAPI app, its CORS/body-limit/error handlers and `deps.py`; the SQLAlchemy
repository, Alembic and persistence through the API (`tests/test_api.py` and
`tests/test_db_repository.py` skip); Celery and Redis integration; Docker build/run (no daemon);
`npm install`, `npm run typecheck` with real `@types/react`, lint of the TypeScript sources (no
TypeScript parser for ESLint); live IMAP, Gmail, SMTP, webhook or LLM; browsers other than
Chromium; a screen-reader or formal accessibility audit.

## Quick start (no extra packages)

Python 3.12+:

```bash
python -m mailflow.demo      # six scenarios, offline
python -m pytest             # needs only pytest; some tests skip without optional packages
```

## Full API setup

```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                             # set POSTGRES_PASSWORD
python -m mailflow.keygen alice admin            # put the printed JSON in MAILFLOW_API_KEYS
docker compose up --build                        # db, redis, migrations, api, worker, beat
```

Without Docker: create a PostgreSQL database, export the variables from `.env` (the app does not
load the file itself), then `alembic upgrade head` and `uvicorn mailflow.api.app:app --reload`.
OpenAPI UI: <http://localhost:8000/docs>. Authenticate with the `X-API-Key` header.
Load the synthetic samples with `POST /api/v1/emails/import-samples` (admin).

### Optional database tests (use empty, disposable databases: they are wiped)

- `MAILFLOW_TEST_PSQL=postgresql://user@host/db` (needs the `psql` client)
- `MAILFLOW_TEST_DATABASE_URL=postgresql+psycopg://user@host/db`

## Pipeline

`adapter → normalise and validate → de-duplicate → analyse → rules → follow-ups → draft → notify`

## Email adapters (`mailflow/core/adapters.py`)

Every adapter yields the same dict: `message_id, thread_id, sender, sender_name, recipients[],
subject, body, html_body, sent_at, attachments[{filename, content_type, size}]`.

| Adapter | Notes |
|---|---|
| `FixtureAdapter(dir)` | `.eml` and `.json` files (`samples/`) |
| `IMAPAdapter` | TLS, read-only, `BODY.PEEK`, unread mail |
| `GmailAdapter` | REST, `gmail.readonly`; you supply a valid access token (no OAuth flow yet) |

Set `MAILFLOW_INGEST_ADAPTER` to have the worker sync every 5 minutes. A new adapter needs only
`name` and `fetch(limit)`. Duplicates are detected by sender plus `Message-ID` (a content hash if
the ID is missing). Each sync reads at most 50 unread messages (the newest for IMAP), with no
cursor or pagination, so a larger unread backlog is not fully imported.

## AI providers (`mailflow/core/ai/`)

- **mock** (default): deterministic English keyword and pattern rules. Every result carries
  `is_mock=true`, `provider="mock"`. `confidence` is a score ratio, not a probability.
- **openai-compatible**: set `MAILFLOW_AI_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL`. Email content is
  sent to that service. If a call fails, MailFlow falls back to the mock, records
  `fallback_reason` and flags the email for a human.
- To add a provider, implement `analyze(email)` and `draft_reply(request)`.

Grounding: extracted entities, tasks, deadline phrases and meeting evidence are dropped unless
they appear literally in the email; due dates are computed by MailFlow. A real model's summary,
category and draft prose **cannot** be fully verified this way, so review them.
Cost is estimated only when the provider reports tokens and you configure prices; otherwise `null`.

## Automation rules (`config/rules.json`)

Rules run in order. Conditions: `category[]`, `priority[]`, `sentiment`, `has_meeting`,
`has_deadline`, `sender_domain`, `flag`, `max_confidence`. Actions: `queue`, `require_human`,
`escalate`, `notify[]`, `draft_tone`, `follow_up_hours`. The first match sets queue, tone and
hours; the other actions accumulate; `"stop": true` ends evaluation. Unknown keys fail at startup.
There is deliberately no auto-send or delete action.

Notification channels: `escalations`, `reminders`, `finance`, `support`, `sales`. They log by
default, or post the subject line and email ID to `MAILFLOW_WEBHOOK_URL`.

## Follow-ups

Kinds: `reply_needed`, `task`, `deadline`, `meeting`. Reply times default to urgent 2 h, high 8 h,
normal 24 h, low 72 h (`FollowUpPolicy`). Deadline reminders fall due 24 h before the deadline.
`sweep` (Celery beat, or `POST /follow-ups/sweep`) reminds once per overdue item and escalates an
email once if still unanswered 48 h after ingestion. "Overdue" is derived at read time.

## Approval and sending

`pending_approval → approved → sending → sent`, plus `rejected`, `cancelled`, `send_uncertain`.

- Only `reviewer`/`admin` can approve or send. Approval names the draft version reviewed.
- Any edit voids approval; content is hashed and re-checked at send time.
- Warnings (commitments, details not found in the source) must be acknowledged; unfilled
  placeholders block approval. These are heuristics, not a fact checker.
- A send is claimed and committed before transmission. One reply per inbound email, and identical
  content to the same recipient is blocked.
- An unknown delivery result is never retried; an admin verifies it and calls `resolve-send`.
- Default sender is dry-run. SMTP needs `MAILFLOW_SENDER=smtp` **and**
  `MAILFLOW_SENDING_ENABLED=true`.
- Reviewers may approve drafts they edited (no two-person rule).

## Security

Roles: `viewer` (read), `agent` (+ ingest, draft, follow-ups), `reviewer` (+ approve, send),
`admin` (+ audit, sample import, resolve-send). API keys are random tokens stored only as SHA-256
hashes. Secrets come from the environment and are redacted from MailFlow logs and audit details.
Header injection is rejected, HTML is reduced to text, control and bidirectional characters are
removed, and only attachment **metadata** is stored (allow-listed types, 10 MB limit). Declared
types and sizes are not verified against content and nothing is virus-scanned. The audit table is
append-only through a database trigger.

Before production: TLS and rate limiting at a proxy, a request body limit, encryption and
retention rules for stored email, per-mailbox access control.

## Other limitations

The frontend keeps the API key in `sessionStorage`, readable by any script on that origin; use
HTTPS and a trusted host. No light/dark theme switch.

Single tenant; English-only mock; analytics, list filtering and sweep load all rows (fine for a
portfolio dataset, not large volumes); email is processed synchronously during ingestion.
