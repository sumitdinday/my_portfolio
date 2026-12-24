"""IssueFlow: self-contained issue tracking service."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
import json
import os
import sqlite3

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parent
STATUS = ("Open", "In progress", "In review", "Resolved")
PRIORITY = ("Low", "Medium", "High", "Critical")
SEVERITY = ("Minor", "Major", "Blocker")
Status = Literal["Open", "In progress", "In review", "Resolved"]
Priority = Literal["Low", "Medium", "High", "Critical"]
Severity = Literal["Minor", "Major", "Blocker"]
EDITABLE = ("title", "description", "status", "priority", "severity", "assignee", "component")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def connect(path):
    c = sqlite3.connect(path, timeout=5)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


@contextmanager
def transaction(db):
    c = connect(db)
    try:
        with c:
            yield c
    finally:
        c.close()


def log(c, issue_id, action, changes):
    c.execute(
        "INSERT INTO events(issue_id,action,changes,created_at) VALUES(?,?,?,?)",
        (issue_id, action, json.dumps(changes), now()),
    )


def initialize(db, demo):
    with transaction(db) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 3 AND 120),
            description TEXT NOT NULL CHECK(length(description)<=3000),
            status TEXT NOT NULL CHECK(status IN ('Open','In progress','In review','Resolved')),
            priority TEXT NOT NULL CHECK(priority IN ('Low','Medium','High','Critical')),
            severity TEXT NOT NULL CHECK(severity IN ('Minor','Major','Blocker')),
            assignee TEXT NOT NULL CHECK(length(assignee)<=80),
            component TEXT NOT NULL CHECK(length(component)<=60),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            issue_id INTEGER NOT NULL REFERENCES issues(id),
            action TEXT NOT NULL CHECK(action IN ('created','updated')),
            changes TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY);
        CREATE INDEX IF NOT EXISTS idx_issues_status ON issues(status,priority);
        CREATE INDEX IF NOT EXISTS idx_events_issue ON events(issue_id,id);
        """)
        c.execute("BEGIN IMMEDIATE")
        if not demo or c.execute("SELECT 1 FROM settings WHERE key='seeded'").fetchone():
            return
        examples = [
            ("Checkout total changes after coupon applied","Expected: price stays consistent after returning to checkout. Actual: discount is removed.","Open","Critical","Blocker","Anika","Checkout"),
            ("Mobile navigation overlaps profile menu","At 390px width open the menu; profile actions are hidden.","In progress","High","Major","Rohan","Frontend"),
            ("API returns 500 for expired refresh token","Expected HTTP 401. Inspect token expiry handling.","In review","High","Major","Meera","Authentication"),
            ("CSV export misses date range filter","Apply date range; exported rows include earlier dates.","Open","Medium","Major","Anika","Reporting"),
            ("Empty search results lack helpful feedback","Show a clear no-results message and reset control.","Open","Low","Minor","Rohan","Frontend"),
            ("Form validation bypasses blank display name","Trim input, then enforce required field.","Resolved","Medium","Major","Meera","Authentication"),
            ("Loading spinner persists after API error","Display retry action when connection fails.","In progress","High","Major","Rohan","Frontend"),
            ("Order status history duplicates latest event","One event per status change expected.","Resolved","Medium","Minor","Anika","Checkout"),
        ]
        for e in examples:
            timestamp = now()
            cursor = c.execute(
                "INSERT INTO issues(title,description,status,priority,severity,assignee,component,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (*e, timestamp, timestamp),
            )
            log(c, cursor.lastrowid, "created", {"title": {"from": None, "to": e[0]}})
        c.execute("INSERT INTO settings VALUES('seeded')")


class IssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=120)
    description: str = Field("", max_length=3000)
    status: Status = "Open"
    priority: Priority = "Medium"
    severity: Severity = "Minor"
    assignee: str = Field("", max_length=80)
    component: str = Field("", max_length=60)


class IssueUpdate(IssueInput):
    version: int = Field(ge=1)


def issue_row(c, issue_id):
    row = c.execute("SELECT * FROM issues WHERE id=?", (issue_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Issue not found")
    return dict(row)


def create_app(db_path=None, seed=None):
    db = str(db_path or os.environ.get("ISSUEFLOW_DB", ROOT / "issueflow.sqlite"))
    if seed is None:
        seed = os.environ.get("ISSUEFLOW_DEMO", "1") == "1"
    initialize(db, seed)
    app = FastAPI(title="IssueFlow API", version="1.0.0")

    @app.get("/api/health")
    def health():
        with transaction(db) as c:
            c.execute("SELECT 1")
        return {"status": "ok"}

    @app.get("/api/issues")
    def list_issues(
        q: str = Query("", max_length=120),
        status: Status | None = None,
        priority: Priority | None = None,
        component: str | None = Query(None, max_length=60),
        sort: Literal["recent", "priority", "oldest"] = "recent",
        limit: int = Query(30, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        conditions, args = [], []
        if q.strip():
            # Treat LIKE special characters literally rather than as wildcards.
            term = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            conditions.append("(title LIKE ? ESCAPE '\\' COLLATE NOCASE OR description LIKE ? ESCAPE '\\' COLLATE NOCASE OR assignee LIKE ? ESCAPE '\\' COLLATE NOCASE OR component LIKE ? ESCAPE '\\' COLLATE NOCASE)")
            args.extend([term] * 4)
        for key, value in (("status", status), ("priority", priority), ("component", component)):
            if value:
                conditions.append(f"{key} = ?")
                args.append(value)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        order = {
            "recent": "updated_at DESC, id DESC",
            "oldest": "created_at ASC, id ASC",
            "priority": "CASE priority WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,updated_at DESC,id DESC",
        }[sort]
        with transaction(db) as c:
            total = c.execute("SELECT COUNT(*) FROM issues" + where, args).fetchone()[0]
            rows = c.execute("SELECT * FROM issues" + where + " ORDER BY " + order + " LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
        return {"items": [dict(r) for r in rows], "total": total, "limit": limit, "offset": offset}

    @app.get("/api/dashboard")
    def dashboard():
        with transaction(db) as c:
            by_status = {s: 0 for s in STATUS}
            by_priority = {p: 0 for p in PRIORITY}
            for r in c.execute("SELECT status,COUNT(*) AS count FROM issues GROUP BY status"):
                by_status[r["status"]] = r["count"]
            for r in c.execute("SELECT priority,COUNT(*) AS count FROM issues GROUP BY priority"):
                by_priority[r["priority"]] = r["count"]
            unresolved_critical = c.execute("SELECT COUNT(*) FROM issues WHERE priority='Critical' AND status!='Resolved'").fetchone()[0]
            components = [r[0] for r in c.execute("SELECT DISTINCT component FROM issues WHERE component!='' ORDER BY component")]
            recent = c.execute("SELECT e.*,i.title FROM events e JOIN issues i ON i.id=e.issue_id ORDER BY e.id DESC LIMIT 6").fetchall()
            activity = [{"id": r["id"],"issue_id": r["issue_id"],"title": r["title"],"action": r["action"],"created_at": r["created_at"]} for r in recent]
        return {"total":sum(by_status.values()),"by_status":by_status,"by_priority":by_priority,"unresolved_critical":unresolved_critical,"components":components,"recent_activity":activity}

    @app.post("/api/issues", status_code=201)
    def create_issue(payload: IssueInput):
        values = payload.model_dump()
        timestamp = now()
        with transaction(db) as c:
            cursor = c.execute("INSERT INTO issues(title,description,status,priority,severity,assignee,component,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                       tuple(values[key] for key in EDITABLE) + (timestamp,timestamp))
            issue_id = cursor.lastrowid
            log(c, issue_id, "created", {k:{"from":None,"to":v} for k,v in values.items() if v})
            return issue_row(c, issue_id)

    @app.get("/api/issues/{issue_id}")
    def detail(issue_id:int):
        with transaction(db) as c:
            item = issue_row(c, issue_id)
            rows = c.execute("SELECT id,action,changes,created_at FROM events WHERE issue_id=? ORDER BY id DESC",(issue_id,)).fetchall()
            item["history"]=[{**dict(r),"changes":json.loads(r["changes"])} for r in rows]
            return item

    @app.put("/api/issues/{issue_id}")
    def update(issue_id:int, payload: IssueUpdate):
        values = payload.model_dump()
        version = values.pop("version")
        with transaction(db) as c:
            # Serialize writers and detect stale versions rather than losing edits.
            c.execute("BEGIN IMMEDIATE")
            previous = issue_row(c, issue_id)
            if previous["version"] != version:
                raise HTTPException(409,"Issue changed since you opened it; refresh and try again")
            changes = {k:{"from":previous[k],"to":v} for k,v in values.items() if previous[k]!=v}
            if changes:
                c.execute("UPDATE issues SET title=?,description=?,status=?,priority=?,severity=?,assignee=?,component=?,updated_at=?,version=version+1 WHERE id=?",
                    tuple(values[key] for key in EDITABLE)+(now(),issue_id))
                log(c, issue_id, "updated", changes)
            return issue_row(c, issue_id)

    app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="frontend")
    return app

app = create_app()
