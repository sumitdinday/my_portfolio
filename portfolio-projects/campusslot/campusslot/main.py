"""FastAPI API with an integrated static frontend; no cloud services required."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
import os
from typing import Literal

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .db import connect, initialize, write_transaction
from . import service

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
Category = Literal["Engineering", "Design", "Career", "Community"]
Availability = Literal["all", "open", "waitlist", "ended"]

class BookInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: int = Field(gt=0)
    student_id: int = Field(gt=0)

class CancelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: int = Field(gt=0)

class EventInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=100)
    category: Category
    description: str = Field(min_length=10, max_length=500)
    venue: str = Field(min_length=2, max_length=100)
    starts_at: datetime
    capacity: int = Field(ge=1, le=1000)

    @field_validator("starts_at")
    @classmethod
    def validate_time(cls, value):
        if value.tzinfo is None:
            raise ValueError("A timezone is required.")
        if value <= datetime.now(timezone.utc):
            raise ValueError("Event must begin in the future.")
        return value.astimezone(timezone.utc)

def create_app(db_path: str | None = None):
    path = db_path or os.environ.get("CAMPUSSLOT_DB", str(ROOT.parent / "data" / "campusslot.sqlite3"))
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        initialize(path)
        yield

    app = FastAPI(title="CampusSlot", version="1.0.0", description="Demo event booking and FIFO waitlist API. Uses synthetic identities, not real authentication.", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.exception_handler(service.ServiceError)
    async def service_error(_: Request, exc: service.ServiceError):
        return JSONResponse(status_code=exc.status, content={"detail": exc.detail})

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/health")
    def health():
        with connect(path) as conn:
            conn.execute("SELECT 1").fetchone()
        return {"status": "ok"}

    @app.get("/api/students")
    def students():
        with connect(path) as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM students ORDER BY id")]

    @app.get("/api/events")
    def events(q: str = Query("", max_length=100), category: Category | None = None, availability: Availability = "all"):
        return service.search_events(path, q.strip(), category or "", availability)

    @app.post("/api/reservations", status_code=201)
    def book(body: BookInput, response: Response):
        result = service.book(path, body.event_id, body.student_id)
        if not result["created"]:
            response.status_code = 200
        return result

    @app.get("/api/reservations")
    def reservations(student_id: int = Query(gt=0), include_cancelled: bool = False):
        return service.list_reservations(path, student_id, include_cancelled)

    @app.post("/api/reservations/{reservation_id}/cancel")
    def cancel(reservation_id: int, body: CancelInput):
        return service.cancel(path, reservation_id, body.student_id)

    @app.get("/api/admin/overview")
    def overview():
        return service.admin_stats(path)

    @app.post("/api/admin/events", status_code=201)
    def create_event(body: EventInput):
        # Demo administrator only. Production deployments require authentication.
        with write_transaction(path) as conn:
            cur = conn.execute(
                "INSERT INTO events(title,category,description,venue,starts_at,capacity) VALUES(?,?,?,?,?,?)",
                (body.title, body.category, body.description, body.venue,
                 body.starts_at.isoformat(timespec="seconds"), body.capacity),
            )
            row = conn.execute(service.COUNT_QUERY + " WHERE e.id=?", (cur.lastrowid,)).fetchone()
            return service.event_with_counts(row)

    return app

app = create_app()
