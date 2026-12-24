# CampusSlot — Interview walkthrough

This is an AI-assisted portfolio implementation. Before listing it as your experience, run the app, read the files, step through the tests, and make at least one change yourself. Be honest about what AI helped implement versus what you understood, reviewed, tested, and extended.

## 45-second project explanation

"CampusSlot is a full-stack demo platform for campus workshop reservations. The interesting part is not just the event listing. It is making seat booking reliable under concurrent requests and preserving queue order. The FastAPI backend stores students, events and reservations in SQLite. The browser queries the API to show seat availability and a student's booking. In the booking service, an immediate write transaction ensures capacity is checked and updated atomically. If an event is full, a new booking goes to the waitlist. Cancelling a confirmed booking promotes the earliest queued student in the same transaction. I can demonstrate this with six synthetic identities and automated integration tests."

Adjust the explanation to your actual involvement; do not claim to have authored AI-generated portions independently.

## Architecture questions

**Why FastAPI?** Typed Pydantic models validate request JSON and the framework generates interactive OpenAPI documentation. A separate service module contains domain rules, so it is convenient to test them.

**Why SQLite?** Simple local setup, reliable transactions, foreign keys, indexes, and no cloud credentials. WAL allows concurrent readers during a write transaction. SQLite still serializes writers, which would limit scale.

**How can overbooking occur?**
Without a transaction, two requests could both observe one empty seat, then both insert a confirmed reservation. With `BEGIN IMMEDIATE`, the first writer obtains the write lock before checking availability. The other waits and reads the committed state. It joins the waitlist. The capacity trigger is defense in depth.

**What makes bookings idempotent?**
A repeated request with the same event and student returns the existing reservation (HTTP 200 rather than 201). A partial unique index additionally enforces one active reservation. Cancellation likewise returns an unchanged outcome when already cancelled. A student who cancelled can make a genuinely new booking.

**How is FIFO ordering ensured?**
Every reservation receives an autoincrement integer ID when inserted. Waitlisted rows for one event are selected in ascending ID order. Promotion and cancellation are committed together, so someone joining at the same moment cannot jump the existing queue.

**Why keep cancelled rows and logs?**
History is valuable for debugging, metrics and auditability. Keep status changes instead of deleting the records. The append-only log captures transitions (including promotion).

**How is SQL injection controlled?**
Search and insert operations use parameters. The search function escapes literal LIKE wildcard characters. Only fixed SQL fragments are assembled based on optional filters.

**How would you scale the system?**
Move to PostgreSQL, lock the target event row in a transaction, preserve the unique index and capacity invariants, add an authenticated API with student/organizer roles, paginate the audit trail, introduce background notification delivery using an outbox, instrument booking latency and conflict rates, and load-test simultaneous reservations.

## Study the implementation in order

1. `campusslot/db.py`: read the schema, triggers and `write_transaction`; sketch the table relationships.
2. `campusslot/service.py`: step through `book` and `cancel`; trace the queue when A cancels and B is promoted.
3. `campusslot/main.py`: inspect validation and HTTP responses with Swagger.
4. `campusslot/static/app.js`: inspect how the form sends JSON, updates the browser, renders status and handles errors.
5. `tests/test_campusslot.py`: run the 15 tests, then change capacity to 3 in one test and adjust its expectations. Revert intentionally incorrect changes.

## Build something of your own next

Pick one extension and implement it with tests:
- Category-count endpoint with indexed query and frontend chips.
- Organizer edit/capacity increase, with atomic multi-student FIFO promotion and safeguards preventing capacity decrease below confirmed seats.
- PostgreSQL migration with per-event row locks.
- Real authentication and role checks (do not use demo identity selection as security).

Use a real Git commit message describing your verified change. Keep the resume and interview claims tied to what you actually reviewed or built.
