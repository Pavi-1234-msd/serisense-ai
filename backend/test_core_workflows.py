import io
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from PIL import Image

from app import app
from services.farm_context import farm_context
from services.leaf_contextual_advisory import build_contextual_leaf_advisory
from services.sericulture_risk_engine import SericultureRiskEngine


class CoreWorkflows(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.leaf = dict(disease="Leaf Rust", confidence=95, predictionId="scan", createdAt=self.now)
        self.climate = dict(stage="Instar 3", temperature=26, humidity=91, status="CRITICAL",
                            createdAt=self.now - timedelta(hours=2))
        self.silk = dict(predictedDisease="Grasserie", matchPercentage=40,
                         createdAt=self.now - timedelta(hours=1))
        auth = patch("middleware.auth.verify_firebase_id_token", return_value={"uid": "owner"})
        db = patch("routes.risk.get_firestore_db")
        state = patch("routes.risk.current", return_value={})
        for mock in (db, state):
            mock.start()
            self.addCleanup(mock.stop)
        auth.start()
        self.addCleanup(auth.stop)
        self.client = app.test_client()
        self.headers = {"Authorization": "Bearer test"}

    def test_boundaries_and_legacy_utc(self):
        climate = dict(self.climate, createdAt=None,
                       createdAtIso=(self.now - timedelta(hours=24)).replace(tzinfo=None).isoformat())
        leaf = dict(self.leaf, createdAt=self.now - timedelta(days=7))
        latest, events, evidence = farm_context([leaf], [climate], [self.silk], now=self.now)
        self.assertEqual(evidence["age_minutes"], {"leaf": 10080, "climate": 1440, "silkworm": 60})
        self.assertEqual([e["type"] for e in events], ["silkworm", "climate", "leaf"])
        self.assertEqual(latest["climate"]["stage"], "Instar 3")
        latest, events, evidence = farm_context([leaf], [climate], [], now=self.now+timedelta(seconds=1))
        self.assertEqual(events, [])
        self.assertEqual(evidence["excluded"]["expired"], 2)

    def test_invalid_rows_do_not_poison_current_context(self):
        leaves = [dict(self.leaf, createdAt=value) for value in (None, "bad-date", self.now+timedelta(days=1))]
        climate = [dict(self.climate, humidity=float("nan")), dict(self.climate, stage="other")]
        latest, events, evidence = farm_context(leaves, climate, [self.silk], now=self.now)
        self.assertEqual(evidence["excluded"]["invalid"], 5)
        self.assertEqual(len(events), 1)
        self.assertIsNone(latest["leaf"])

    def test_latest_five_across_modules(self):
        leaves = [dict(self.leaf, createdAt=self.now-timedelta(hours=n)) for n in range(8, 2, -1)]
        _, events, _ = farm_context(leaves, [self.climate], [self.silk], now=self.now)
        self.assertEqual([e["type"] for e in events], ["silkworm", "climate", "leaf", "leaf", "leaf"])

    def test_uncertain_results_do_not_amplify_pathology(self):
        for disease in ["Disease Free leaves", "Leaf Rust", "Leaf Spot"]:
            leaf = dict(self.leaf, disease=disease, confidence=69.9)
            _, events, _ = farm_context([leaf], [self.climate], [], now=self.now)
            result = SericultureRiskEngine.evaluate(leaf, self.climate, None, events)
            self.assertIn("LEAF_LOW_CONFIDENCE", result["rule_ids"])
            for rule in ("CROSS_HUMIDITY_PATHOLOGY_RISK", "CROSS_REPEATED_EVENT", "LEAF_DISEASE_FREE"):
                self.assertNotIn(rule, result["rule_ids"])
            advisory = build_contextual_leaf_advisory(leaf)
            self.assertIn("Retake", advisory["actions"]["immediate_check"][0])

    @patch("routes.silkworm.save_silkworm_diagnosis_firestore")
    def test_ambiguous_and_invalid_stage_do_not_save(self, save):
        for signs in [["larvae_sluggish"], ["stop_feeding", "larvae_sluggish"],
                      ["skin_fragile", "milky_white_fluid", "white_fungal_growth", "reddish_pink_spots"]]:
            response = self.client.post("/api/silkworm/diagnose", headers=self.headers, json={"symptoms": signs})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json["reason_code"], "ambiguous_symptoms")
        response = self.client.post("/api/silkworm/diagnose", headers=self.headers,
                                    json={"symptoms": ["milky_white_fluid"], "stage": "Instar 99"})
        self.assertEqual(response.status_code, 400)
        save.assert_not_called()

    @patch("routes.silkworm.save_silkworm_diagnosis_firestore", return_value=("id", {}))
    def test_deduplication_before_save(self, save):
        data = {"symptoms": ["milky_white_fluid"] * 2, "stage": "Not sure"}
        result = self.client.post("/api/silkworm/diagnose", headers=self.headers, json=data)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(save.call_args.kwargs["selected_symptoms"], ["milky_white_fluid"])

    def test_climate_limits(self):
        climate = app.config["CLIMATE_SERVICE"]
        for stage, limits in climate.rules.items():
            t, h = limits["ideal_temp_max"], limits["ideal_humidity_max"]
            for dt, dh, expected in [(0, 0, "SAFE"), (2, 5, "WARNING"), (2.1, 0, "CRITICAL"), (0, 5.1, "CRITICAL")]:
                self.assertEqual(climate.evaluate(stage, t+dt, h+dh)["status"], expected)

    @patch("routes.risk.get_user_leaf_history_firestore")
    @patch("routes.risk.get_user_climate_history_firestore")
    @patch("routes.risk.get_user_silkworm_history_firestore")
    def test_expired_only_is_insufficient(self, silk, climate, leaf):
        old = self.now - timedelta(days=8)
        for mock, row in [(leaf, self.leaf), (climate, self.climate), (silk, self.silk)]:
            mock.return_value = [dict(row, createdAt=old)]
        risk = self.client.get("/api/risk/current?uid=other", headers=self.headers).json
        self.assertEqual(risk["status"], "INSUFFICIENT_DATA")
        self.assertEqual(risk["evidence"]["excluded"]["expired"], 3)
        self.assertFalse(any(risk["latest_assessments"].values()))
        for mock in (leaf, climate, silk):
            mock.assert_called_once_with("owner", limit=10)

    @patch("routes.leaf.upload_leaf_image_to_storage", return_value=None)
    @patch("routes.leaf.save_leaf_prediction_firestore", return_value=("scan", {}))
    def test_leaf_and_dashboard_use_same_evidence(self, *_):
        from contextlib import ExitStack
        model = MagicMock(ready=True)
        model.predict.return_value = dict(disease="Leaf Rust", confidence=95, predictions={}, report={})
        with ExitStack() as stack:
            stack.enter_context(patch.dict(app.config, LEAF_SERVICE=model))
            for route in ("leaf", "risk"):
                for name, row in [("leaf", self.leaf), ("climate", self.climate), ("silkworm", self.silk)]:
                    stack.enter_context(patch(f"routes.{route}.get_user_{name}_history_firestore", return_value=[row]))
            image = io.BytesIO()
            Image.new("RGB", (100, 100), "green").save(image, "PNG")
            image.seek(0)
            result = self.client.post("/api/leaf/predict", headers=self.headers, data={"image": (image, "test.png")})
            risk = self.client.get("/api/risk/current", headers=self.headers).json
            advisory = result.json["data"]["contextual_advisory"]
            self.assertEqual(advisory["risk_score"], risk["risk_score"])
            self.assertEqual(advisory["factors"], risk["factors"])
            self.assertEqual(advisory["current_context"]["historical_events_analyzed"], 3)
            self.assertEqual(advisory["farm_context"]["recent_leaf_activity"], "No prior leaf records found")
