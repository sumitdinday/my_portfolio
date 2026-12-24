# CampusSlot

**Campus events, sorted.** A full-stack portfolio demonstration where students discover campus events, reserve seats, join FIFO waitlists, and cancel reservations. Organizers can create demo events, view capacity metrics, and inspect an audit trail.

CampusSlot focuses on a real backend problem: **how do we sell or reserve a limited resource without overbooking or letting a newly arrived student skip an existing queue?** It includes a database-level capacity guard, serialised write transactions, idempotent booking, and automatic queue promotion.

> Learning project: the initial implementation was AI-assisted. Run it, study its transactions and tests, and make your own contributions before discussing personal implementation experience. The identities and events are synthetic; this is not a live campus service.

## Run locally

Requires Python 3.10+ (tested with Python 3.12).

```bash
python3 -m venv .venv
source .venv/bin/activate           # macOS / Linux
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn campusslot.main:app --reload
```

- App: <http://127.0.0.1:8000>
- OpenAPI/Swagger: <http://127.0.0.1:8000/docs>
- Health: <http://127.0.0.1:8000/api/health>

The app seeds six synthetic students and six upcoming events on first start. It keeps your demo bookings in `data/campusslot.sqlite3`; subsequent starts preserve them. To start with a fresh demo safely, choose another database file, e.g. `CAMPUSSLOT_DB=data/new-demo.sqlite3 python -m uvicorn campusslot.main:app`.

No API keys, paid accounts, JavaScript dependency installation, or real student information are needed.

## Try it in 60 seconds

1. Start as **Aarav (Demo)**. Search for **Design a REST API**. It has two reserved seats and one existing waiting student.
2. Join the waitlist. Open **My reservations**: you are position #2.
3. Switch to **Neha (Demo)** and cancel that event. **Isha (Demo)** automatically receives the seat.
4. Switch back to Aarav; your queue position is now #1. Switch to **Kabir (Demo)** and cancel his seat, then back to Aarav; your reservation is confirmed.
5. Open the **Organizer dashboard** to view current occupancy, queue counts and recent promotion events. Create a new event with a capacity of 1, return to Discover and book it with two different identities.

## Features

| Area | Implemented |
| --- | --- |
| Student UX | Search title, description and venue; category/availability filtering; live seat and waitlist counts; responsive event cards |
| Reservations | Confirm if capacity allows; otherwise queue; cancel; view active/cancelled bookings; automatic FIFO promotion |
| Correctness | SQLite `BEGIN IMMEDIATE` around capacity decisions; partial unique index prevents duplicate active reservations; database triggers reject overbooking |
| Admin demo | Create future events, capacity dashboard, counts of confirmed/waitlisted/cancelled reservations and recent action history |
| Persistence | SQLite WAL mode, foreign keys, indexes, durable reservation records and audit events |
| API | FastAPI OpenAPI docs, validated request bodies, parameterized SQL, structured error responses, health endpoint |
| Testing | Automated HTTP integration, transactional race, persistence, validation and regression tests |

## Stack and architecture

```mermaid
flowchart LR
  Browser["Responsive HTML/CSS/JS"] -->|"HTTP JSON"| API["FastAPI / Pydantic"]
  API --> Service["Reservation service"]
  Service -->|"BEGIN IMMEDIATE"| DB[("SQLite • WAL")]
  API --> DB
  DB --- Tables["students · events · reservations · reservation_log"]
```

The frontend uses native DOM and Fetch APIs (no bundler). FastAPI serves it on the same origin as the API. The service layer separates booking business rules from routing; the database module manages schema, connections, transactions and demo fixtures.

### Data model

- `students`: synthetic identity and department.
- `events`: title, category, venue, UTC start time and capacity.
- `reservations`: event/student foreign keys, active or cancelled status, creation/update timestamps. A partial unique index permits only one active reservation per student per event while retaining cancelled history.
- `reservation_log`: immutable booking/cancellation/promotion entries linked to reservations.

### Booking transaction and queue rules

1. Acquire SQLite's write lock with `BEGIN IMMEDIATE`.
2. Validate the student and event, reject events already started, and return any existing active reservation (idempotent request).
3. Count confirmed seats and choose `confirmed` or `waitlisted`.
4. Insert the reservation and audit entry, then commit. A database trigger rejects a confirmed insert/update above capacity even if the service makes a mistake.
5. Cancellation uses the same transaction. Cancelling a confirmed seat promotes the lowest waiting reservation ID atomically. Cancelling a waitlisted reservation does not free a seat. IDs provide deterministic first-in, first-out order even if timestamps tie.

The important invariant is `confirmed <= capacity` at every committed state. Promoting the first queued reservation in the same write transaction as cancellation prevents a new arrival from taking the freed seat ahead of the existing queue.

## API examples

All timestamps are ISO-8601 with time zones. Paths are under `/api`.

| Method and endpoint | Purpose |
|---|---|
| GET `/students` | Synthetic identities |
| GET `/events?q=git&category=Engineering&availability=open` | Search and filter |
| POST `/reservations` | Body: `{"event_id":1,"student_id":1}` — 201 if new, 200 if already booked |
| GET `/reservations?student_id=1&include_cancelled=true` | Student booking list |
| POST `/reservations/{id}/cancel` | Body: `{"student_id":1}` |
| GET `/admin/overview` | Reconciled utilization and audit data |
| POST `/admin/events` | Create validated demo event |

```bash
curl -X POST http://127.0.0.1:8000/api/reservations \
  -H 'Content-Type: application/json' \
  -d '{"event_id":1,"student_id":1}'
```

Examples use only local synthetic data. An invalid student/event returns a 404, an already-started event returns a 409, and bad request fields return 422.

## Tests

```bash
python -m unittest discover -s tests -v
node --check campusslot/static/app.js  # optional syntax check with Node.js
```

The test suite uses temporary SQLite databases, not your demo database. It exercises the actual FastAPI HTTP routes, demo seeding and persistence, SQL wildcard escaping, ownership checks, queue ordering, capacity protection, input validation, concurrent duplicate submissions and a concurrent cancel/book race.

Optional browser end-to-end test (requires a local Chromium binary):

```bash
pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
# If using a system Chromium instead:
# CHROMIUM_PATH=/path/to/chromium python tests/browser_smoke.py
```

## Docker

```bash
docker build -t campusslot .
docker run --rm -p 127.0.0.1:8000:8000 -v campusslot-data:/app/data campusslot
```

Bind to loopback because the app intentionally has demo-only identity switching and no production authentication.

## Limitations and next steps

- This is a **local demo with synthetic identities**. The organizer endpoints are not authenticated. Connecting it to real campus records or exposing it publicly would require genuine login, authorization by role, CSRF controls where cookies are used, rate limiting, data retention/privacy controls, and production operations.
- SQLite allows only one writer at a time, so it is suitable for this prototype. To scale to many institutions or write-heavy traffic, migrate to PostgreSQL and design explicit per-event row locking/transaction isolation, queue monitoring, and load tests.
- The waitlist position is read live when the UI refreshes or changes identity; there is no push notification, email/SMS, payment, real identity verification, or production deployment.
- This prototype does not automatically archive/cancel past events or collect attendance. Add those as distinct workflows.
- See [interview walkthrough](docs/INTERVIEW.md) for a study plan and extension exercises.
