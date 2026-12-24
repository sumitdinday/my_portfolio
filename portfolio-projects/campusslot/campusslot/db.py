"""SQLite persistence and deterministic demo fixtures."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    venue TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity BETWEEN 1 AND 1000)
);
CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id),
    student_id INTEGER NOT NULL REFERENCES students(id),
    status TEXT NOT NULL CHECK (status IN ('confirmed', 'waitlisted', 'cancelled')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_reservation
    ON reservations(event_id, student_id) WHERE status IN ('confirmed', 'waitlisted');
CREATE INDEX IF NOT EXISTS event_queue ON reservations(event_id, status, id);
CREATE INDEX IF NOT EXISTS student_activity ON reservations(student_id, status, id);
CREATE TABLE IF NOT EXISTS reservation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reservation_id INTEGER NOT NULL REFERENCES reservations(id),
    event_id INTEGER NOT NULL REFERENCES events(id),
    action TEXT NOT NULL CHECK (action IN ('confirmed','waitlisted','cancelled','promoted')),
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS reservation_insert_capacity
BEFORE INSERT ON reservations
WHEN NEW.status = 'confirmed'
    AND (SELECT COUNT(*) FROM reservations WHERE event_id=NEW.event_id AND status='confirmed')
        >= (SELECT capacity FROM events WHERE id=NEW.event_id)
BEGIN
    SELECT RAISE(ABORT, 'event capacity reached');
END;
CREATE TRIGGER IF NOT EXISTS reservation_update_capacity
BEFORE UPDATE OF status,event_id ON reservations
WHEN NEW.status = 'confirmed'
    AND (SELECT COUNT(*) FROM reservations WHERE event_id=NEW.event_id
         AND status='confirmed' AND id<>OLD.id)
        >= (SELECT capacity FROM events WHERE id=NEW.event_id)
BEGIN
    SELECT RAISE(ABORT, 'event capacity reached');
END;
"""

def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

@contextmanager
def connect(path: str):
    connection = sqlite3.connect(path, timeout=15, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=15000")
    try:
        yield connection
    finally:
        connection.close()

@contextmanager
def write_transaction(path: str):
    """Acquire a reserved SQLite write lock before reading shared capacity."""
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.rollback()
            raise
        else:
            conn.commit()

def reserve_log(conn, reservation_id: int, event_id: int, action: str, timestamp: str):
    conn.execute(
        "INSERT INTO reservation_log(reservation_id,event_id,action,created_at) VALUES(?,?,?,?)",
        (reservation_id, event_id, action, timestamp),
    )

def initialize(path: str, demo: bool = True):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
    if demo:
        seed(path)

def seed(path: str):
    # Relative dates keep the demo useful on the next day or year.
    base = datetime.now(timezone.utc).replace(hour=9, minute=0, second=0, microsecond=0)
    samples = [
        ("Design a REST API", "Engineering", "Hands-on workshop: design endpoints, validation and status codes.", "Innovation Lab A", 2, 1),
        ("UI Design Sprint", "Design", "Turn a product brief into an accessible mobile interface in teams.", "Studio 204", 12, 2),
        ("Git & Open Source", "Engineering", "Contribute a small change using branches, issues and pull requests.", "Computer Lab 3", 4, 3),
        ("Founders' Pitch Clinic", "Career", "Practice a short pitch and receive constructive peer feedback.", "Seminar Hall", 8, 5),
        ("Data Visualisation Lab", "Engineering", "Create charts, explore trends and communicate data clearly.", "Digital Lab", 3, 6),
        ("Film Club Screening", "Community", "Join a student-led screening and a moderated discussion.", "Auditorium", 30, 7),
    ]
    with write_transaction(path) as conn:
        if conn.execute("SELECT 1 FROM students LIMIT 1").fetchone():
            return
        conn.executemany(
            "INSERT INTO students(id,name,department) VALUES(?,?,?)",
            [(1, "Aarav (Demo)", "Computer Science"), (2, "Neha (Demo)", "Design"),
             (3, "Kabir (Demo)", "Engineering"), (4, "Isha (Demo)", "Business"),
             (5, "Riya (Demo)", "Computer Science"), (6, "Dev (Demo)", "Engineering")],
        )
        for title, category, description, venue, cap, days in samples:
            start = (base + timedelta(days=days)).isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO events(title,category,description,venue,starts_at,capacity) VALUES(?,?,?,?,?,?)",
                (title, category, description, venue, start, cap),
            )
        now = utc_now()
        # First event is full with a pre-existing waiting student; use another
        # demo identity to cancel and observe FIFO promotion.
        for event, student, status in [(1, 2, "confirmed"), (1, 3, "confirmed"), (1, 4, "waitlisted"),
                                       (3, 1, "confirmed"), (5, 2, "confirmed"), (5, 3, "confirmed")]:
            cur = conn.execute(
                "INSERT INTO reservations(event_id,student_id,status,created_at,updated_at) VALUES(?,?,?,?,?)",
                (event, student, status, now, now),
            )
            reserve_log(conn, cur.lastrowid, event, status, now)
