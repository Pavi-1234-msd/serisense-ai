"""HTTP regression tests. Use an in-memory SQL URL and mocked cloud clients."""
import io
import unittest
from unittest.mock import patch, MagicMock
from PIL import Image
from app import app


def photo():
    stream = io.BytesIO()
    Image.new("RGB", (32, 32), "green").save(stream, "PNG")
    stream.seek(0)
    return stream, "test.png"


class StabilizationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        auth = patch("middleware.auth.verify_firebase_id_token", return_value={"uid": "farmer-a"})
        auth.start()
        self.addCleanup(auth.stop)
        self.headers = {"Authorization": "Bearer test"}

    def test_cors(self):
        for origin, allowed in [("https://serisense-ai.vercel.app", True),
                                ("https://unrelated.example", False)]:
            for method in ("get", "options"):
                response = getattr(self.client, method)("/api/live", headers={
                    "Origin": origin, "Access-Control-Request-Method": "GET"})
                self.assertEqual(response.headers.get("Access-Control-Allow-Origin"),
                                 origin if allowed else None)

    @patch("app.get_firestore_db")
    def test_readiness_and_liveness(self, database):
        with patch.dict(app.config, LEAF_SERVICE=MagicMock(ready=True)), patch("app.monotonic", return_value=1):
            self.assertEqual(self.client.get("/api/health").status_code, 200)
        with patch.dict(app.config, LEAF_SERVICE=MagicMock(ready=False)), patch("app.monotonic", return_value=100):
            result = self.client.get("/api/health")
            self.assertEqual(result.status_code, 503)
            self.assertFalse(result.json["model_ready"])
        database.side_effect = RuntimeError("private error")
        with patch("app.monotonic", return_value=200):
            result = self.client.get("/api/health")
            self.assertEqual(result.status_code, 503)
            self.assertEqual(result.json["database"], "Unavailable")
            self.assertEqual(self.client.get("/api/live").status_code, 200)

    @patch("routes.climate.save_climate_check_firestore")
    def test_climate_save_and_validation(self, save):
        save.return_value = ("abc", {})
        data = dict(stage="Instar 3", temperature=26, humidity=80, uid="other")
        for stage in app.config["CLIMATE_SERVICE"].rules:
            result = self.client.post("/api/climate/check", json=dict(data, stage=stage), headers=self.headers)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(save.call_args.args[0], "farmer-a")
        for change in [dict(stage="bad"), dict(humidity=101), dict(humidity="nan"),
                       dict(temperature="inf"), dict(temperature=True)]:
            self.assertEqual(self.client.post("/api/climate/check", json={**data, **change},
                                              headers=self.headers).status_code, 400)
        self.assertEqual(save.call_count, 6)
        save.return_value = (None, None)
        self.assertEqual(self.client.post("/api/climate/check", json=data, headers=self.headers).status_code, 503)

    @patch("routes.silkworm.save_silkworm_diagnosis_firestore")
    def test_silkworm(self, save):
        save.return_value = ("abc", {})
        for symptoms, code in [([], 400), (["unknown"], 400), (["milky_white_fluid"], 200)]:
            result = self.client.post("/api/silkworm/diagnose", headers=self.headers,
                                      json={"symptoms": symptoms})
            self.assertEqual(result.status_code, code)
        self.assertEqual(save.call_args.kwargs["uid"], "farmer-a")
        save.return_value = (None, None)
        result = self.client.post("/api/silkworm/diagnose", headers=self.headers,
                                  json={"symptoms": ["milky_white_fluid"]})
        self.assertEqual(result.status_code, 503)

    def test_image_errors(self):
        with patch.dict(app.config, LEAF_SERVICE=MagicMock(ready=False)):
            self.assertEqual(self.scan().status_code, 503)
        with patch.dict(app.config, LEAF_SERVICE=MagicMock(ready=True)):
            self.assertEqual(self.client.post("/api/leaf/predict", headers=self.headers,
                             data={"image": (io.BytesIO(b"invalid"), "wrong.png")}).status_code, 400)
        self.assertEqual(self.client.get("/uploads/test.png").status_code, 404)

    def scan(self):
        return self.client.post("/api/leaf/predict", headers=self.headers, data={"image": photo()})

    @patch("routes.leaf.get_user_leaf_history_firestore", return_value=[])
    @patch("routes.leaf.get_user_climate_history_firestore", return_value=[])
    @patch("routes.leaf.get_user_silkworm_history_firestore", return_value=[])
    @patch("routes.leaf.upload_leaf_image_to_storage", return_value=None)
    @patch("routes.leaf.save_leaf_prediction_firestore")
    def test_leaf_save(self, save, upload, *_):
        classifier = MagicMock(ready=True)
        classifier.predict.return_value = dict(disease="Leaf Rust", confidence=88,
                                               predictions={"Leaf Rust": 88}, report={})
        with patch.dict(app.config, LEAF_SERVICE=classifier):
            save.return_value = ("test-id", {})
            result = self.scan()
            self.assertEqual(result.status_code, 200)
            self.assertIsNone(result.json["data"]["storagePath"])
            advisory = result.json["data"]["contextual_advisory"]
            self.assertTrue(advisory["assessment_summary"])
            self.assertEqual(advisory["risk_level"], advisory["risk_context"]["risk_level"])
            self.assertIn("current_context", advisory)
            self.assertEqual(save.call_args.args[0], "farmer-a")
            save.return_value = (None, None)
            self.assertEqual(self.scan().status_code, 503)

    @patch("firebase.firestore_service.get_firestore_db", side_effect=RuntimeError("private"))
    def test_failed_history_not_empty(self, _):
        result = self.client.get("/api/leaf/history", headers=self.headers)
        self.assertEqual(result.status_code, 500)
        self.assertNotIn("private", result.get_data(as_text=True))

    def test_history_fields_for_existing_clients(self):
        from firebase.firestore_service import history_fields
        data = history_fields({"predictedDisease": "Example", "matchPercentage": 70,
                               "temperatureCorrection": "Check again"})
        self.assertEqual(data["predicted_disease"], data["predictedDisease"])
        self.assertEqual(data["match_percentage"], 70)
        self.assertEqual(data["temperature_correction"], "Check again")

    def test_auth_required(self):
        for path in ("leaf/history", "climate/history", "silkworm/history", "dashboard/summary"):
            self.assertEqual(self.client.get("/api/" + path).status_code, 401)

    @patch("routes.auth.get_firestore_db")
    def test_profile_auth_and_reserved_fields(self, database):
        path = "/api/auth/firebase/profile"
        self.assertEqual(self.client.get(path).status_code, 401)
        for data in ({"role": "admin"}, {"uid": "x"}, {"password": "invalid"},
                     {"phone": []}, {"preferred_language": "unknown"}):
            self.assertEqual(self.client.put(path, headers=self.headers, json=data).status_code, 400)
        database.assert_not_called()

    @patch("routes.auth.get_firestore_db")
    @patch("routes.auth.save_farmer_profile")
    def test_profile_owner(self, save, database):
        path = "/api/auth/firebase/profile"
        users = database.return_value.collection.return_value
        ref = users.document.return_value
        ref.get.return_value.to_dict.return_value = {"full_name": "Test", "private": "hidden"}
        response = self.client.put(path, headers=self.headers, json={"full_name": " Test "})
        self.assertEqual(response.status_code, 200)
        users.document.assert_called_with("farmer-a")
        self.assertEqual(save.call_args.args[-1], {"full_name": "Test"})
        self.assertEqual(response.json["user"]["uid"], "farmer-a")
        self.assertNotIn("private", response.json["user"])
        self.assertEqual(self.client.get(path, headers=self.headers).json, response.json)
        save.assert_called_once()

    @patch.dict("os.environ", {"FIREBASE_STORAGE_BUCKET": ""})
    @patch("firebase.firestore_service.storage.bucket")
    def test_assessment_only_skips_bucket(self, bucket):
        from firebase.firestore_service import upload_leaf_image_to_storage
        self.assertIsNone(upload_leaf_image_to_storage("owner", "photo.jpg", b"test"))
        bucket.assert_not_called()

    @patch("routes.leaf.upload_leaf_image_to_storage")
    @patch("routes.leaf.save_leaf_prediction_firestore")
    def test_demo_classifies_without_saving(self, save, upload):
        model = MagicMock(ready=True)
        model.predict.return_value = {"disease": "Leaf Spot", "confidence": 90}
        with patch.dict(app.config, LEAF_SERVICE=model):
            response = self.client.post("/api/leaf/predict", headers=self.headers,
                                        data={"image": photo(), "demo": "true"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["data"]["demo"])
        model.predict.assert_called_once()
        save.assert_not_called()
        upload.assert_not_called()
