# Interview walkthrough

## 30-second summary

"IssueFlow is an AI-assisted portfolio prototype for tracking software defects. It uses a FastAPI JSON API and SQLite database behind a responsive browser dashboard. It supports reporting and triaging issues, combined searching and filtering, audit history, and conflict detection so stale edits do not silently overwrite newer ones. I am studying and extending the implementation."

Only describe work you actually completed yourself, and be transparent about assistance. Replace the last sentence with what you can demonstrate after you run and understand it.

## Five-minute live demo

1. Launch the server and show the overview dashboard with fictional seeded issues.
2. Create a new high-priority issue with clear reproduction steps, severity and assigned component.
3. Search for the issue, combine status and priority filters, then edit its status from Open to In progress.
4. Show the issue's field history. Discuss how one transaction updates the issue, increments its version and appends an event.
5. Open the same issue in two tabs or use the API docs. Edit and save in one, then save a stale edit in the second: the API returns 409. Explain why this is safer than last-write-wins.
6. Open /docs, inspect GET /api/issues and POST /api/issues, and run the unit tests.

## Core concepts to learn

- **REST:** GET reads state, POST creates a ticket, PUT replaces the ticket's editable attributes. HTTP 422 indicates invalid request fields; 404 missing ID; 409 stale version.
- **Optimistic concurrency:** the browser remembers the ticket version. The server compares it with the current value. A successful edit increments it. An update based on an older version receives a conflict instead of destroying data.
- **SQLite:** a small database in a file. A transaction groups the issue update and its history insert; rollback means the database never records only one of them. BEGIN IMMEDIATE acquires a write reservation before the version check.
- **SQL injection prevention:** SQL parameter placeholders pass values separately from query structure. Filter keys and sort expressions are chosen from fixed code, not raw user text. LIKE escaping means % and _ are literal search characters, not arbitrary wildcard commands.
- **Input validation:** Pydantic rejects invalid enumerations and lengths. SQLite constraints provide a second layer. The frontend gives required-field controls but is not the trusted validation boundary.
- **Cross-site scripting (XSS):** title and description are untrusted. Escape them before rendering markup. Do not use arbitrary HTML in a description.
- **Testing:** the temporary test database removes shared state and makes tests repeatable. A concurrent test has two writes using the same initial version: exactly one succeeds.

## Questions to practice

- What would you do if two engineers edit the same ticket? What does 409 mean?
- Why not count resolved tickets using JavaScript alone? How does the database aggregate them?
- Why is issue.history not stored as a comma-separated string inside the issues table?
- What happens if appending an event fails after updating a ticket?
- When would you move from SQLite to PostgreSQL?
- What access controls and data isolation are necessary before hosting this app for multiple teams?

## Independent extensions

Implement one of these to develop real ownership:

1. Add an assignee filter and a corresponding API test.
2. Add a changelog export endpoint with CSV injection protection for spreadsheet cells.
3. Add role-based authentication and tests covering team isolation.
4. Add indexed full-text search with SQLite FTS5 and benchmark on 1,000 generated tickets.
5. Create a CI workflow that runs the unit suite on every push.

Commit your genuine changes as you complete them. Be prepared to explain the implementation and show what you changed.

