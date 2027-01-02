import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
from PIL import Image, ImageDraw

from app import app
from evaluate_leaf import manifest, summarize
from services.leaf_service import LeafClassifierService, InvalidScores, prepare, validate_scores


def photo(color="green", size=100, detail=True):
    image = Image.new("RGB", (size, size), color)
    if detail:
        ImageDraw.Draw(image).rectangle((0, 0, size // 2, size), fill="black")
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


class ValidationTests(unittest.TestCase):
    def setUp(self):
        with patch.object(LeafClassifierService, "_load_model"):
            self.service = LeafClassifierService(str(Path(__file__).parent))
        self.service.keras_model = MagicMock()

    def test_preprocessing(self):
        batch, reason = prepare(photo())
        self.assertIsNone(reason)
        self.assertEqual(batch.shape, (1, 224, 224, 3))
        self.assertEqual(batch.dtype, np.float32)
        np.testing.assert_allclose(batch[0, 100, 200], [0, 128 / 255, 0])

    def test_quality_checks_precede_inference(self):
        for data, reason in [(photo(size=32), "too_small"), (photo("blue"), "insufficient_foliage"),
                             (photo(detail=False), "low_detail"), (photo("white", detail=False), "low_detail")]:
            self.assertEqual(self.service.predict(data)["reason_code"], reason)
        self.service.keras_model.predict.assert_not_called()

    def test_discolored_foliage_and_warm_backgrounds(self):
        self.assertIsNone(prepare(photo((220, 200, 140)))[1])
        self.assertEqual(prepare(photo((195, 135, 110)))[1], "insufficient_foliage")

    def test_malformed_scores(self):
        for output in ([[1, 0]], [[.1, .2, .3]], [[np.nan, 0, 1]], [[1.1, -.1, 0]], [[np.inf, 0, 1]]):
            with self.assertRaises(InvalidScores):
                validate_scores(output)

    def test_class_mapping_and_demo(self):
        for i, label in enumerate(["Disease Free leaves", "Leaf Rust", "Leaf Spot"]):
            self.service.keras_model.predict.return_value = np.eye(3)[i:i+1]
            self.assertEqual(self.service.predict(photo())["disease"], label)
        self.service.keras_model.predict.return_value = [[.49, .48, .03]]
        self.assertEqual(self.service.predict(photo(), demo=True)["confidence"], 49)

    @patch("routes.leaf.upload_leaf_image_to_storage")
    @patch("routes.leaf.save_leaf_prediction_firestore")
    @patch("middleware.auth.verify_firebase_id_token", return_value={"uid": "qa"})
    def test_retake_and_invalid_scores_are_never_saved(self, auth, save, upload):
        with patch.dict(app.config, LEAF_SERVICE=self.service):
            for scores, code in [([.49, .48, .03], 400), ([.39, .32, .29], 400), ([0, 0, 0], 503)]:
                self.service.keras_model.predict.return_value = [scores]
                res = app.test_client().post("/api/leaf/predict", headers={"Authorization": "Bearer test"},
                                             data={"image": (io.BytesIO(photo()), "test.png")})
                self.assertEqual(res.status_code, code)
                if code == 400:
                    self.assertEqual(res.json["reason_code"], "uncertain")
        save.assert_not_called()
        upload.assert_not_called()

    def test_no_unsupported_metrics(self):
        metrics = app.test_client().get("/api/admin/model-metrics").json["metrics"]
        self.assertFalse(metrics["verified"])
        self.assertIsNone(metrics["performance"]["accuracy"])
        self.assertEqual(metrics["confusion_matrix"]["matrix"], [[None] * 3] * 3)

    def test_retake_denominators(self):
        report = summarize([(0, 0, None), (1, 1, None), (2, None, "uncertain"), (2, 1, None)])
        self.assertEqual(report["coverage"], 75)
        self.assertEqual(report["correct_all"], 50)
        self.assertEqual(report["accuracy_accepted"], 66.67)
        self.assertEqual(report["classes"]["Leaf Rust"]["precision"], 50)
        self.assertEqual(report["classes"]["Leaf Spot"]["recall"], 0)
        with self.assertRaises(ValueError):
            summarize([(0, 0, None)])

    def test_split_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.png").write_bytes(photo())
            (root / "b.png").write_bytes(photo("olive"))
            csv = root / "test.csv"
            header = "path,label,group,split\na.png,Leaf Rust,tree1,train\n"
            for line in ["b.png,Leaf spot,tree1,test", "a.png,Leaf Rust,tree2,test"]:
                csv.write_text(header + line)
                with self.assertRaises(ValueError):
                    manifest(csv, "test")
            csv.write_text(header + "b.png,Leaf spot,tree2,test")
            self.assertEqual(manifest(csv, "test")[0][0][1], 2)
