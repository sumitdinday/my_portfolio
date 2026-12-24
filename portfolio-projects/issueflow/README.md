# IssueFlow

A self-contained issue-tracking workspace for small software teams. The browser app and REST service share one origin and use a local SQLite database; no API keys, external accounts, or cloud services are needed.

**AI-assisted portfolio prototype.** This implementation was generated with AI assistance for learning, verification and further hands-on development. Do not describe it as commercial software, a production deployment, or independently authored work.

## What you can do

- Create and edit issue tickets with title, description, workflow status, severity, priority, assignee and component.
- Search descriptions, titles, assignees and components; combine filters; sort by priority or date; paginate results.
- See live totals, unresolved critical issues, resolution rate, status distribution and recent activity.
- Open a ticket to inspect field-level change history.
- Prevent stale concurrent edits from silently overwriting newer changes: the server rejects a version mismatch with HTTP 409.
- Start with eight clearly fictional demo tickets, or set one environment variable for an empty workspace.

## Run locally

Requirements: Python 3.10+ and pip. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate     # macOS / Linux
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload
```

Open **http://127.0.0.1:8000** in your browser. The OpenAPI interactive reference is at **http://127.0.0.1:8000/docs**.

By default, `issueflow.sqlite` is created next to the source and demo examples are seeded just once.

To use a separate database without starter data:

```bash
ISSUEFLOW_DB=./my-workspace.sqlite ISSUEFLOW_DEMO=0 python -m uvicorn app:app
```

Changes persist across restarts. All dates are stored in UTC and displayed using your browser's local timezone. The database is ignored by Git.

## Architecture

```
Browser (HTML / CSS / vanilla JS)
         │  HTTP + JSON
         ▼
FastAPI routes ─── Pydantic request models
         │  SQL queries / transaction boundaries
         ▼
SQLite
 ├── issues       (current issue state, optimistic version)
 ├── events       (append-only field-level history via the API)
 └── settings     (idempotent demo initialization)
```

- **Frontend:** responsive sidebar, accessible form labels and native dialog, status badges, data-driven dashboard and server-side filtered table. Render untrusted issue text as escaped HTML and encode search parameters.
- **Backend:** structured REST endpoints, constrained fields and enum values, parameterized SQL, read/write database connection per operation, foreign keys, and transaction-scoped event logging. `BEGIN IMMEDIATE` serializes edits before validating their optimistic version, so the issue and audit event are committed together.
- **Storage:** SQLite for a dependency-free local database. The status/priority and event indexes support typical board filtering and history queries. Free-text search uses escaped LIKE patterns; a full-text index could improve performance for larger boards.

### API overview

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/health | Health check |
| GET | /api/dashboard | Aggregates and activity |
| GET | /api/issues | Search, filters, ordering and pagination |
| POST | /api/issues | Create ticket (201) |
| GET | /api/issues/{id} | Ticket and event history |
| PUT | /api/issues/{id} | Update with current version; stale edit returns 409 |

Example create request:

```bash
curl -X POST http://127.0.0.1:8000/api/issues \
  -H 'Content-Type: application/json' \
  -d '{"title":"Payment button is disabled","priority":"High","component":"Checkout"}'
```

See the OpenAPI docs for the complete update model: PUT is a full update, requiring the currently displayed version, and all editable values should be included to retain their values.

## Tests

```bash
python -m unittest discover -s tests -v
```

The automated API suite verifies creation, validation, persistence, search and filtering, pagination, dashboard aggregates, audit history, 404s, and stale/concurrent edits. Tests use temporary databases (not your workspace).

For the optional end-to-end browser smoke test:

```bash
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
```

To use an installed Chromium, set `CHROMIUM_PATH=/path/to/chromium`. Set `SCREENSHOT_DIR=docs` to capture dashboard and mobile screenshots. The test starts a temporary app server, creates a ticket, filters it, edits its status, verifies the audit event, resets filters, switches views, and verifies mobile page width.

## Deliberate limitations

This is a local single-workspace prototype, not a deployed multi-tenant issue tracker. Assignee names are plain text, not authenticated accounts. There is no access control, notification delivery, attachment upload, delete endpoint, or role restriction. The history is append-only under these routes but not cryptographically tamper-proof. SQLite serializes writers; production multi-user deployment should introduce authenticated membership, role checks, migrations, PostgreSQL and deployment/security testing. Never expose the demo server or put sensitive tickets in it without those safeguards.

## Interview preparation

See [INTERVIEW.md](INTERVIEW.md) for a practical walkthrough, design trade-offs, and independent extension tasks. Run and study the app before discussing it with a recruiter.

