"""Business logic for booking seats and maintaining a fair FIFO waitlist."""
from .db import connect, reserve_log, utc_now, write_transaction
from datetime import datetime, timezone

class ServiceError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail

def student_exists(conn, student_id):
    if not conn.execute("SELECT 1 FROM students WHERE id=?", (student_id,)).fetchone():
        raise ServiceError(404, "Demo student not found.")

def future_event(conn, event_id):
    event = conn.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
    if not event:
        raise ServiceError(404, "Event not found.")
    if datetime.fromisoformat(event["starts_at"]) <= datetime.now(timezone.utc):
        raise ServiceError(409, "This event has already started.")
    return event

def event_with_counts(row):
    data = dict(row)
    remaining = data["capacity"] - data["confirmed"]
    data["remaining"] = remaining
    data["availability"] = "ended" if datetime.fromisoformat(data["starts_at"]) <= datetime.now(timezone.utc) else ("open" if remaining else "waitlist")
    return data

COUNT_QUERY = """
SELECT e.*, COALESCE(r.confirmed,0) AS confirmed, COALESCE(r.waitlisted,0) AS waitlisted
FROM events e LEFT JOIN (
    SELECT event_id, SUM(status='confirmed') AS confirmed, SUM(status='waitlisted') AS waitlisted
    FROM reservations GROUP BY event_id
) r ON e.id=r.event_id
"""

def search_events(path, query="", category="", availability="all"):
    clauses, args = [], []
    if query:
        # Escape wildcard tokens so the search is literal and parameterized.
        term = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        clauses.append("(e.title LIKE ? ESCAPE '\\' OR e.description LIKE ? ESCAPE '\\' OR e.venue LIKE ? ESCAPE '\\')")
        args.extend([term] * 3)
    if category:
        clauses.append("e.category=?")
        args.append(category)
    with connect(path) as conn:
        rows = conn.execute(COUNT_QUERY + (" WHERE " + " AND ".join(clauses) if clauses else "") + " ORDER BY e.starts_at,e.id", args).fetchall()
    events = [event_with_counts(row) for row in rows]
    return [event for event in events if availability == "all" or event["availability"] == availability]

def reservation_snapshot(conn, reservation_id):
    row = conn.execute("""
      SELECT r.*, e.title, e.category, e.venue, e.starts_at, s.name AS student_name,
        CASE WHEN r.status='waitlisted' THEN
            (SELECT COUNT(*) FROM reservations q
             WHERE q.event_id=r.event_id AND q.status='waitlisted' AND q.id<=r.id)
        ELSE NULL END AS queue_position
      FROM reservations r JOIN events e ON e.id=r.event_id JOIN students s ON s.id=r.student_id
      WHERE r.id=?
    """, (reservation_id,)).fetchone()
    return dict(row) if row else None

def book(path, event_id, student_id):
    with write_transaction(path) as conn:
        student_exists(conn, student_id)
        event = future_event(conn, event_id)
        existing = conn.execute(
            "SELECT id FROM reservations WHERE event_id=? AND student_id=? AND status IN ('confirmed','waitlisted')",
            (event_id, student_id),
        ).fetchone()
        if existing:
            return {"reservation": reservation_snapshot(conn, existing["id"]), "created": False}
        confirmed = conn.execute("SELECT COUNT(*) FROM reservations WHERE event_id=? AND status='confirmed'", (event_id,)).fetchone()[0]
        status = "confirmed" if confirmed < event["capacity"] else "waitlisted"
        now = utc_now()
        cur = conn.execute(
            "INSERT INTO reservations(event_id,student_id,status,created_at,updated_at) VALUES(?,?,?,?,?)",
            (event_id, student_id, status, now, now),
        )
        reserve_log(conn, cur.lastrowid, event_id, status, now)
        return {"reservation": reservation_snapshot(conn, cur.lastrowid), "created": True}

def cancel(path, reservation_id, student_id):
    with write_transaction(path) as conn:
        student_exists(conn, student_id)
        reservation = conn.execute("SELECT * FROM reservations WHERE id=?", (reservation_id,)).fetchone()
        # Return a 404 instead of disclosing another demo participant's booking.
        if not reservation or reservation["student_id"] != student_id:
            raise ServiceError(404, "Reservation not found for this student.")
        if reservation["status"] == "cancelled":
            return {"reservation": reservation_snapshot(conn, reservation_id), "promoted": False, "changed": False}
        future_event(conn, reservation["event_id"])
        now = utc_now()
        conn.execute("UPDATE reservations SET status='cancelled',updated_at=? WHERE id=?", (now, reservation_id))
        reserve_log(conn, reservation_id, reservation["event_id"], "cancelled", now)
        promoted = False
        if reservation["status"] == "confirmed":
            first = conn.execute(
                "SELECT id FROM reservations WHERE event_id=? AND status='waitlisted' ORDER BY id LIMIT 1",
                (reservation["event_id"],),
            ).fetchone()
            if first:
                conn.execute("UPDATE reservations SET status='confirmed',updated_at=? WHERE id=?", (now, first["id"]))
                reserve_log(conn, first["id"], reservation["event_id"], "promoted", now)
                promoted = True
        return {"reservation": reservation_snapshot(conn, reservation_id), "promoted": promoted, "changed": True}

def list_reservations(path, student_id, include_cancelled=False):
    with connect(path) as conn:
        student_exists(conn, student_id)
        where = "student_id=?" + ("" if include_cancelled else " AND status!='cancelled'")
        rows = conn.execute("SELECT id FROM reservations WHERE " + where + " ORDER BY id DESC", (student_id,)).fetchall()
        return [reservation_snapshot(conn, row["id"]) for row in rows]

def admin_stats(path):
    # One read transaction gives a consistent snapshot across all queries.
    with connect(path) as conn:
        conn.execute("BEGIN")
        events = [event_with_counts(row) for row in conn.execute(COUNT_QUERY + " ORDER BY e.starts_at").fetchall()]
        counts = conn.execute("SELECT status,COUNT(*) AS number FROM reservations GROUP BY status").fetchall()
        stats = {key: 0 for key in ("confirmed","waitlisted","cancelled")}
        stats.update({row["status"]: row["number"] for row in counts})
        audit = conn.execute("""
          SELECT l.id,l.action,l.created_at,e.title,s.name AS student_name
          FROM reservation_log l JOIN reservations r ON r.id=l.reservation_id
          JOIN events e ON e.id=l.event_id JOIN students s ON s.id=r.student_id
          ORDER BY l.id DESC LIMIT 20
        """).fetchall()
        conn.commit()
    return {
        "totals": {"events": len(events), "capacity": sum(e["capacity"] for e in events), **stats,
                   "upcoming_events": sum(e["availability"]!="ended" for e in events)},
        "events": events,
        "audit": [dict(row) for row in audit],
    }
