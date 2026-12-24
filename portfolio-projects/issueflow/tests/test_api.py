import os
import tempfile
from pathlib import Path
import unittest
from concurrent.futures import ThreadPoolExecutor

# Importing the ASGI entry point should not put test data in the working tree.
_boot = tempfile.TemporaryDirectory()
os.environ["ISSUEFLOW_DB"] = str(Path(_boot.name) / "boot.sqlite")
os.environ["ISSUEFLOW_DEMO"] = "0"

from fastapi.testclient import TestClient
from app import create_app


class TestIssueFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "test.sqlite"
        self.client = TestClient(create_app(self.db, seed=False))

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def create(self, **changes):
        payload = {
            "title": "Broken checkout button",
            "description": "Clicking pay does nothing",
            "priority": "High",
            "assignee": "Asha",
            "component": "Checkout",
            **changes,
        }
        response = self.client.post("/api/issues", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def edit(self, issue, **changes):
        data = {k: issue[k] for k in ["title","description","status","priority","severity","assignee","component","version"]}
        return self.client.put(f"/api/issues/{issue['id']}", json={**data, **changes})

    def test_index_and_health(self):
        self.assertIn("IssueFlow", self.client.get("/").text)
        self.assertEqual(self.client.get("/api/health").json(), {"status":"ok"})
        self.assertEqual(self.client.get("/api/issues").json()["total"], 0)

    def test_create_edit_audit_history_dashboard(self):
        item = self.create(priority="Critical")
        self.assertEqual(item["status"], "Open")
        self.assertEqual(item["version"], 1)
        self.assertEqual(self.client.get("/api/dashboard").json()["unresolved_critical"], 1)
        updated_response = self.edit(item, status="Resolved", description="Fixed in checkout handler")
        self.assertEqual(updated_response.status_code, 200)
        updated = updated_response.json()
        self.assertEqual(updated["version"], 2)
        detail = self.client.get(f"/api/issues/{item['id']}").json()
        self.assertEqual(detail["history"][0]["changes"]["status"], {"from":"Open","to":"Resolved"})
        self.assertEqual(detail["history"][1]["action"],"created")
        dashboard = self.client.get("/api/dashboard").json()
        self.assertEqual(dashboard["unresolved_critical"],0)
        self.assertEqual(dashboard["by_status"]["Resolved"], 1)

    def test_search_filter_pagination_sort(self):
        self.create(title="Broken checkout button", priority="High", component="Checkout", assignee="Asha")
        self.create(title="Search empty state", priority="Low", component="Web", status="Resolved")
        self.create(title="Checkout total error", priority="Critical", component="Checkout")
        self.assertEqual(self.client.get("/api/issues", params={"q":"CHECKOUT"}).json()["total"], 2)
        self.assertEqual(self.client.get("/api/issues", params={"status":"Resolved","component":"Web"}).json()["total"],1)
        result = self.client.get("/api/issues", params={"priority":"High","q":"Asha"}).json()
        self.assertEqual(result["total"],1)
        self.assertEqual(self.client.get("/api/issues", params={"sort":"priority","limit":1}).json()["items"][0]["priority"],"Critical")
        self.assertEqual(self.client.get("/api/issues", params={"sort":"priority","limit":1,"offset":1}).json()["items"][0]["priority"],"High")
        self.assertEqual(self.client.get("/api/issues", params={"q":"%"}).json()["total"],0)
        self.assertEqual(self.client.get("/api/issues", params={"q":"' OR 1=1 --"}).json()["total"],0)

    def test_validation(self):
        for data in [{"title":" "},{"title":"x"*121},{"title":"Valid title","status":"Done"},
                     {"title":"Valid title","severity":"Severe"},{"title":"Valid title","unknown":"oops"}]:
            self.assertEqual(self.client.post("/api/issues",json=data).status_code,422)
        self.assertEqual(self.client.get("/api/issues",params={"limit":500}).status_code,422)

    def test_missing_issue(self):
        self.assertEqual(self.client.get("/api/issues/999").status_code,404)
        item=self.create()
        self.assertEqual(self.edit({**item,"id":999},title="New title").status_code,404)

    def test_stale_update_and_noop(self):
        item = self.create()
        no_op = self.edit(item).json()
        self.assertEqual(no_op["version"],1)
        self.assertEqual(len(self.client.get(f"/api/issues/{item['id']}").json()["history"]),1)
        self.assertEqual(self.edit(item,status="In progress").status_code,200)
        stale = self.edit(item,status="Resolved")
        self.assertEqual(stale.status_code,409)
        self.assertEqual(self.client.get(f"/api/issues/{item['id']}").json()["status"],"In progress")

    def test_concurrent_edit_prevents_lost_update(self):
        item = self.create()
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.edit,item,status="In progress")
            second = pool.submit(self.edit,item,status="Resolved")
        self.assertEqual(sorted([first.result().status_code,second.result().status_code]),[200,409])
        detail = self.client.get(f"/api/issues/{item['id']}").json()
        self.assertEqual(detail["version"],2)
        self.assertEqual(len(detail["history"]),2)

    def test_persistence_and_idempotent_seed(self):
        item = self.create()
        with TestClient(create_app(self.db, seed=False)) as reopened:
            self.assertEqual(reopened.get(f"/api/issues/{item['id']}").json()["title"],item["title"])
        with TestClient(create_app(self.db, seed=True)) as seeded:
            count=seeded.get("/api/issues").json()["total"]
            self.assertEqual(count,9)
        with TestClient(create_app(self.db, seed=True)) as restarted:
            self.assertEqual(restarted.get("/api/issues").json()["total"],count)


if __name__ == "__main__":
    unittest.main()
