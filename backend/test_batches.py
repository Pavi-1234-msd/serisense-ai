import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from app import app
from services.batches import change_batch, check_input, Conflict, scoped


class BatchTests(unittest.TestCase):
    def test_auth_required(self):
        for path in ["", "/records/leaf", "/records/climate", "/records/silkworm", "/records/followup"]:
            self.assertEqual(app.test_client().get("/api/batches" + path).status_code, 401)
        self.assertEqual(app.test_client().post("/api/batches").status_code, 401)

    def test_bad_input(self):
        for data in [None, {}, {"action": "start", "name": " "}, {"action": "start", "name": "a"*61},
                     {"action": "start", "name": "x", "due": "2026-02-30"},
                     {"action": "followup", "batchId": "1", "note": "a"*501}, {"action": "close"}]:
            with self.assertRaises(ValueError):
                check_input(data)

    def test_legacy_scope(self):
        rows = [{"id": 1}, {"id": 2, "cycleId": None}, {"id": 3, "cycleId": "a"}]
        self.assertEqual(scoped(rows, {}), rows[:2])
        self.assertEqual(scoped(rows, {"cycleId": "a"}), rows[2:])
        self.assertEqual(scoped(rows, {"cycleId": "b"}), [])


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST", "").startswith(("localhost:", "127.0.0.1:")),
                     "Run inside the local Firestore emulator")
class BatchIntegration(unittest.TestCase):
    def setUp(self):
        from google.cloud.firestore import Client
        from google.auth.credentials import AnonymousCredentials
        self.db = Client(project="demo-serisense", credentials=AnonymousCredentials())
        self.uid = "owner"
        for target in ("routes.batches", "routes.dashboard", "routes.risk", "firebase.firestore_service"):
            mock = patch(target + ".get_firestore_db", return_value=self.db)
            mock.start()
            self.addCleanup(mock.stop)
        auth = patch("middleware.auth.verify_firebase_id_token", side_effect=lambda *_: {"uid": self.uid})
        auth.start()
        self.addCleanup(auth.stop)
        self.client = app.test_client()
        self.headers = {"Authorization": "Bearer test"}

    def call(self, path, payload=None, status=200):
        response = self.client.open("/api/" + path, headers=self.headers,
                                    method="POST" if payload else "GET", json=payload)
        self.assertEqual(response.status_code, status, response.json)
        return response.json

    def test_concurrent_starts(self):
        owner = self.db.collection("users").document("race")
        def start(i):
            try:
                change_batch(self.db, owner, dict(action="start", name=str(i)))
                return True
            except Conflict:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(start, [1, 2])), 1)

    def test_workflow(self):
        from firebase.firestore_service import get_admin_overview_stats_firestore, save_leaf_prediction_firestore
        users = self.db.collection("users")
        users.document("owner").set({"role": "farmer", "full_name": "Farmer"})
        users.document("qa").set({"role": "farmer", "email": "serisense-qa-phase4-test@example.com"})
        users.document("admin").set({"role": "ADMIN"})
        self.call("batches", dict(action="start", name="A", uid="other"))
        active = self.call("batches")["active"]
        key = active["batchId"]
        self.call("batches", dict(action="start", name="B"), 409)
        self.call("batches", dict(action="followup", batchId=key, note="Retested", due="2030-01-01"))
        self.assertEqual(self.call("batches")["active"]["followups"], 1)
        self.call("climate/check", dict(stage="Instar 3", temperature=26, humidity=80, batchId="forged"))
        self.call("silkworm/diagnose", dict(symptoms=["milky_white_fluid"]))
        save_leaf_prediction_firestore("owner", dict(disease="Leaf Rust", confidence=95), "test.jpg")
        self.assertEqual(self.call("risk/current")["batchId"], key)
        self.assertEqual(self.call("dashboard/summary")["active_batch"]["batchId"], key)
        for kind in ("climate", "silkworm", "leaf", "followup"):
            rows = self.call("batches/records/" + kind)["history"]
            self.assertEqual(rows[0]["batchId"], key)
        self.uid = "qa"
        self.assertIsNone(self.call("batches?uid=owner")["active"])
        self.assertEqual(self.call("batches/records/followup?uid=owner")["history"], [])
        self.call("batches", dict(action="close", batchId=key), 409)
        self.call("climate/check", dict(stage="Instar 3", temperature=28, humidity=90))
        self.uid = "owner"
        self.call("batches", dict(action="close", batchId=key))
        self.call("batches", dict(action="followup", batchId=key, note="late"), 409)
        self.assertEqual(self.call("risk/current")["status"], "INSUFFICIENT_DATA")
        self.call("batches", dict(action="start", name="B"))
        self.assertEqual(self.call("risk/current")["status"], "INSUFFICIENT_DATA")
        self.assertEqual(len(self.call("climate/history")["history"]), 1)
        stats = get_admin_overview_stats_firestore()["stats"]
        self.assertEqual(stats["total_farmers"], 1)
        self.assertEqual(stats["total_climate_checks"], 1)
        self.assertEqual(stats["leaf_classes"], {"Leaf Rust": 1})
        self.assertEqual((stats["active_batches"], stats["closed_batches"], stats["total_followups"]), (1, 1, 1))

    def test_pagination(self):
        self.uid = "pages"
        from datetime import datetime, timezone
        collection = self.db.collection("users").document(self.uid).collection("followups")
        batch = self.db.batch()
        for _ in range(52):
            stamp = datetime(2025, 1, 1, tzinfo=timezone.utc)
            batch.set(collection.document(), dict(createdAt=stamp))
            leaf = self.db.collection("users").document(self.uid).collection("leafPredictions").document()
            batch.set(leaf, dict(createdAt=stamp, disease="Leaf Spot", confidence=90))
        batch.commit()
        self.assertEqual(self.call("dashboard/summary")["stats"]["total_leaf_scans"], 52)
        first = self.call("batches/records/followup")
        second = self.call("batches/records/followup?after=" + first["next"])
        self.assertEqual(len({r["id"] for r in first["history"] + second["history"]}), 52)
        self.assertIsNone(second["next"])
        self.call("batches/records/followup?after=bad/path", status=400)
        self.call("batches/records/private", status=404)
