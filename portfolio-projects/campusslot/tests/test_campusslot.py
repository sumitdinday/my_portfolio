"""HTTP integration, business invariants, persistence and concurrency checks."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from fastapi.testclient import TestClient
from campusslot.main import create_app
from campusslot.db import connect, write_transaction, utc_now
from campusslot import service


class CampusSlotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "test.sqlite3")
        self.client_context = TestClient(create_app(self.path))
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.tmp.cleanup()

    def create_event(self, capacity=1):
        response = self.client.post("/api/admin/events", json={
            "title":"Test Coding Workshop", "category":"Engineering",
            "description":"An integration test workshop for booking logic.",
            "venue":"Test lab", "capacity":capacity,
            "starts_at":(datetime.now(timezone.utc)+timedelta(days=2)).isoformat(),
        })
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def book(self, event, student):
        response = self.client.post("/api/reservations", json={"event_id":event, "student_id":student})
        self.assertIn(response.status_code, (200,201), response.text)
        return response.json()["reservation"]

    def cancel(self, reservation, student):
        response = self.client.post(f"/api/reservations/{reservation}/cancel", json={"student_id":student})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def events(self, event):
        result = self.client.get("/api/events").json()
        return next(row for row in result if row["id"]==event)

    def bookings(self, student):
        return self.client.get("/api/reservations", params={"student_id":student,"include_cancelled":True}).json()

    def test_entrypoint_and_static_assets(self):
        response=self.client.get("/")
        self.assertEqual(response.status_code,200)
        self.assertIn("CampusSlot",response.text)
        self.assertEqual(self.client.get("/static/app.js").status_code,200)
        self.assertEqual(self.client.get("/static/styles.css").status_code,200)
        self.assertEqual(self.client.get("/api/health").json(),{"status":"ok"})

    def test_seed_is_idempotent_and_persistent(self):
        self.assertEqual(len(self.client.get("/api/students").json()),6)
        event=self.create_event()
        first=self.book(event,1)
        with TestClient(create_app(self.path)) as reopened:
            self.assertEqual(len(reopened.get("/api/students").json()),6)
            saved=reopened.get("/api/reservations?student_id=1").json()
            self.assertTrue(any(r["id"]==first["id"] for r in saved))
            self.assertEqual(len(reopened.get("/api/events").json()),7)

    def test_search_filters_and_literal_wildcards(self):
        self.assertEqual(len(self.client.get("/api/events?q=rest").json()),1)
        self.assertEqual(self.client.get("/api/events",params={"q":"%"}).json(),[])
        self.assertEqual(self.client.get("/api/events",params={"q":"_"}).json(),[])
        self.assertEqual(self.client.get("/api/events",params={"q":"' OR 1=1 --"}).json(),[])
        self.assertEqual(self.client.get("/api/events",params={"q":"Innovation Lab"}).json()[0]["id"],1)
        items=self.client.get("/api/events",params={"category":"Engineering","availability":"waitlist"}).json()
        self.assertEqual([row["id"] for row in items],[1])

    def test_booking_capacity_and_idempotence(self):
        event=self.create_event()
        first=self.book(event,1)
        duplicate=self.client.post("/api/reservations",json={"event_id":event,"student_id":1})
        self.assertEqual(duplicate.status_code,200)
        self.assertFalse(duplicate.json()["created"])
        self.assertEqual(duplicate.json()["reservation"]["id"],first["id"])
        second=self.book(event,2)
        self.assertEqual(first["status"],"confirmed")
        self.assertEqual(second["status"],"waitlisted")
        self.assertEqual(second["queue_position"],1)
        self.assertEqual(self.events(event)["remaining"],0)

    def test_cancel_promotes_oldest_waiting_and_reindexes_queue(self):
        event=self.create_event()
        one=self.book(event,1)
        two=self.book(event,2)
        three=self.book(event,3)
        self.assertEqual(three["queue_position"],2)
        result=self.cancel(one["id"],1)
        self.assertTrue(result["promoted"])
        self.assertEqual(result["reservation"]["status"],"cancelled")
        two_new=next(x for x in self.bookings(2) if x["id"]==two["id"])
        three_new=next(x for x in self.bookings(3) if x["id"]==three["id"])
        self.assertEqual(two_new["status"],"confirmed")
        self.assertIsNone(two_new["queue_position"])
        self.assertEqual(three_new["queue_position"],1)
        self.assertEqual(self.events(event)["confirmed"],1)
        self.assertEqual(self.events(event)["waitlisted"],1)
        audit=self.client.get("/api/admin/overview").json()["audit"]
        self.assertEqual(audit[0]["action"],"promoted")

    def test_cancelled_waitlist_does_not_release_seat_or_promote(self):
        event=self.create_event()
        one=self.book(event,1)
        two=self.book(event,2)
        three=self.book(event,3)
        self.assertFalse(self.cancel(two["id"],2)["promoted"])
        self.assertEqual(self.events(event)["confirmed"],1)
        self.assertEqual(next(x for x in self.bookings(3) if x["id"]==three["id"])["queue_position"],1)
        self.assertTrue(self.cancel(one["id"],1)["promoted"])
        self.assertFalse(self.cancel(one["id"],1)["changed"])
        self.assertEqual(self.events(event)["confirmed"],1)
        active=self.client.get("/api/reservations",params={"student_id":1}).json()
        self.assertFalse(any(x["id"]==one["id"] for x in active))

    def test_rebook_after_cancelling_waitlist_joins_back(self):
        event=self.create_event()
        self.book(event,1)
        second=self.book(event,2)
        self.book(event,3)
        self.cancel(second["id"],2)
        again=self.book(event,2)
        self.assertGreater(again["id"],second["id"])
        self.assertEqual(again["queue_position"],2)

    def test_cancel_open_seat_and_rebook(self):
        event=self.create_event()
        old=self.book(event,1)
        self.assertFalse(self.cancel(old["id"],1)["promoted"])
        self.assertEqual(self.events(event)["remaining"],1)
        new=self.book(event,1)
        self.assertGreater(new["id"],old["id"])
        self.assertEqual(new["status"],"confirmed")

    def test_unknown_ids_and_ownership(self):
        event=self.create_event()
        first=self.book(event,1)
        self.assertEqual(self.client.post(f"/api/reservations/{first['id']}/cancel",json={"student_id":2}).status_code,404)
        self.assertEqual(self.client.post("/api/reservations",json={"event_id":999,"student_id":1}).status_code,404)
        self.assertEqual(self.client.get("/api/reservations?student_id=999").status_code,404)
        self.assertEqual(self.client.post("/api/reservations",json={"event_id":event,"student_id":999}).status_code,404)
        self.assertEqual(self.events(event)["confirmed"],1)

    def test_validation_and_ended_events(self):
        event=self.create_event()
        reservation=self.book(event,1)
        self.assertEqual(self.client.post("/api/reservations",json={"event_id":event,"student_id":0}).status_code,422)
        body={"title":"Bad","category":"Engineering","description":"Description long enough.","capacity":0,
              "starts_at":"2027-01-01T09:00:00Z","venue":"Lab"}
        self.assertEqual(self.client.post("/api/admin/events",json=body).status_code,422)
        body.update({"capacity":1,"starts_at":"2020-01-01T09:00:00Z"})
        self.assertEqual(self.client.post("/api/admin/events",json=body).status_code,422)
        body["starts_at"]="2099-01-01T09:00:00"
        self.assertEqual(self.client.post("/api/admin/events",json=body).status_code,422)
        with write_transaction(self.path) as conn:
            conn.execute("UPDATE events SET starts_at=? WHERE id=?", ("2020-01-01T00:00:00+00:00",event))
        self.assertEqual(self.events(event)["availability"],"ended")
        self.assertEqual(self.client.post("/api/reservations",json={"event_id":event,"student_id":2}).status_code,409)
        self.assertEqual(self.client.post(f"/api/reservations/{reservation['id']}/cancel",json={"student_id":1}).status_code,409)

    def test_database_rejects_overbooking_even_if_service_bypassed(self):
        event=self.create_event()
        self.book(event,1)
        with self.assertRaises(sqlite3.IntegrityError):
            with write_transaction(self.path) as conn:
                conn.execute("INSERT INTO reservations(event_id,student_id,status,created_at,updated_at) VALUES(?,?,?,?,?)",
                             (event,2,"confirmed",utc_now(),utc_now()))
        self.assertEqual(self.events(event)["confirmed"],1)

    def test_multiple_simultaneous_http_requests_cannot_overbook(self):
        event=self.create_event(capacity=2)
        barrier=threading.Barrier(6)
        def request(student):
            barrier.wait(timeout=10)
            # One client per thread; all hit the same persisted database.
            with TestClient(create_app(self.path)) as c:
                r=c.post("/api/reservations",json={"event_id":event,"student_id":student})
                return r.status_code,r.json()
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures=[pool.submit(request,s) for s in range(1,7)]
            responses=[f.result(timeout=30) for f in futures]
        self.assertTrue(all(status==201 for status,_ in responses))
        bookings=[payload["reservation"] for _,payload in responses]
        self.assertEqual(sum(b["status"]=="confirmed" for b in bookings),2)
        self.assertEqual(sum(b["status"]=="waitlisted" for b in bookings),4)
        self.assertEqual(sorted(b["queue_position"] for b in bookings if b["status"]=="waitlisted"),[1,2,3,4])
        self.assertEqual(self.events(event)["remaining"],0)

    def test_simultaneous_duplicate_requests_create_one_record(self):
        event=self.create_event(capacity=2)
        barrier=threading.Barrier(6)
        def request(_):
            barrier.wait(timeout=10)
            return service.book(self.path,event,1)
        with ThreadPoolExecutor(max_workers=6) as pool:
            rows=list(pool.map(request,range(6)))
        self.assertEqual(sum(r["created"] for r in rows),1)
        self.assertEqual(len({r["reservation"]["id"] for r in rows}),1)
        self.assertEqual(self.events(event)["confirmed"],1)

    def test_cancellation_racing_with_booking_preserves_existing_queue(self):
        event=self.create_event()
        current=self.book(event,1)
        next_up=self.book(event,2)
        barrier=threading.Barrier(2)
        def cancellation():
            barrier.wait(timeout=10)
            return service.cancel(self.path,current["id"],1)
        def new_booking():
            barrier.wait(timeout=10)
            return service.book(self.path,event,3)
        with ThreadPoolExecutor(max_workers=2) as pool:
            one=pool.submit(cancellation); two=pool.submit(new_booking)
            self.assertTrue(one.result()["promoted"])
            self.assertEqual(two.result()["reservation"]["status"],"waitlisted")
        self.assertEqual(next(x for x in self.bookings(2) if x["id"]==next_up["id"])["status"],"confirmed")
        self.assertEqual(self.events(event)["confirmed"],1)
        self.assertEqual(self.events(event)["waitlisted"],1)

    def test_admin_overview_reconciles_totals(self):
        results=self.client.get("/api/admin/overview").json()
        for key in ("confirmed","waitlisted","capacity"):
            self.assertEqual(results["totals"][key],sum(e[key] for e in results["events"]))
        self.assertEqual(results["totals"]["events"],len(results["events"]))
        self.assertGreaterEqual(len(results["audit"]),1)

if __name__=="__main__":
    unittest.main()
