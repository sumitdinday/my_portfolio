# Selected software projects

Three runnable portfolio prototypes, built with AI assistance for hands-on learning and further development. They use local, fictional demo data or controlled local HTTP endpoints and do not require external paid services.

| Project | What it demonstrates | Verified tests |
|---|---|---|
| [API Pulse](apipulse/) | Live HTTP health checks, scheduling, latency, rolling uptime, incident detection and recovery | 12 tests, including live HTTP scheduler/outage/recovery |
| [IssueFlow](issueflow/) | Issue tracking, REST APIs, search, filtering, audit history, concurrency control | 8 automated API tests |
| [CampusSlot](campusslot/) | Event reservations, atomic capacity checks, FIFO waitlist promotions, persistence | 15 tests, including concurrent bookings |

**35 automated tests passed across the three projects.** Each includes a local setup guide, test suite and interview walkthrough. Python 3.10+ is recommended; run each app from its own project directory according to its README. The live backend endpoints and JavaScript syntax were verified. Full browser interaction testing was unavailable in the build environment; none are production deployments. API Pulse monitors only its controlled local endpoints; do not expose this demo to external networks.

Before interviews, run each application, inspect its API docs, explain its data model and trade-offs, and make an independent extension. Do not claim independently authored work or a commercial deployment.

## Standalone repositories

The three projects are published as independent repositories: [API Pulse](https://github.com/sumitdinday/api-pulse), [IssueFlow](https://github.com/sumitdinday/issueflow), and [CampusSlot](https://github.com/sumitdinday/campusslot). The source folders here are a portfolio snapshot; use the standalone repositories for project development, test workflows and setup. GitHub Pages can host the showcase page, not the Python backends.
