import os
import hashlib
from pathlib import Path
from threading import Lock
import io
import json
import numpy as np
from PIL import Image, ImageOps

try:
    import ai_edge_litert.interpreter as tflite
    TFLITE_AVAILABLE = True
except ImportError as exc:
    print(f"[WARN] LiteRT unavailable: {exc}")
    try:
        import tflite_runtime.interpreter as tflite
        TFLITE_AVAILABLE = True
    except ImportError:
        try:
            import tensorflow as tf
            TFLITE_AVAILABLE = False
        except ImportError:
            TFLITE_AVAILABLE = False

CLASS_NAMES = ['Disease Free leaves', 'Leaf Rust', 'Leaf Spot']

class InvalidScores(RuntimeError):
    pass


def validate_scores(output):
    scores = np.asarray(output)
    if (scores.shape != (1, len(CLASS_NAMES)) or not np.isfinite(scores).all()
            or np.any(scores < 0) or np.any(scores > 1)
            or not np.isclose(scores.sum(), 1.0, atol=0.001)):
        raise InvalidScores("Invalid leaf classifier probabilities")
    return scores[0]


def prepare(image_bytes):
    with Image.open(io.BytesIO(image_bytes), formats=("JPEG", "PNG")) as source:
        if source.width * source.height > 40_000_000:
            raise ValueError("Image exceeds upload pixel limit")
        if min(source.size) < 64:
            return None, "too_small"
        image = ImageOps.exif_transpose(source).convert("RGB").resize((224, 224))
    pixels = np.asarray(image, dtype=np.float32)
    r, g, b = pixels.transpose(2, 0, 1)
    # Conservative photo checks only. Color cannot establish plant species.
    if pixels.std(axis=(0, 1)).max() < 3:
        return None, "low_detail"
    green = (g > r * 1.02) & (g > b * 1.15) & (g > 35)
    rust = (r > 90) & (g > 75) & (b < 70) & (np.abs(r - g) < 45) & (g > b * 1.3)
    warm = (r > 80) & (g > 40) & (b > 20) & (r - g > 12) & (g > b)
    # Yellowing leaves can have more red than green even away from lesions.
    yellow_green = (g >= r * 0.88) & (g > b * 1.15) & (g > 35)
    ratio = np.mean(green | rust)
    if np.mean(yellow_green) >= 0.20:
        return pixels[None] / 255.0, None
    if ratio < 0.02 or (np.mean(warm) > 0.18 and ratio < 0.22):
        return None, "insufficient_foliage"
    return pixels[None] / 255.0, None


def uncertain(scores):
    # Provisional safeguards, not calibrated probabilities of correctness.
    second, first = sorted(map(float, scores))[-2:]
    return first < 0.40 or first - second < 0.05


def retake(reason):
    return dict(is_invalid=True, reason_code=reason, disease="Invalid Image",
                confidence=0.0, predictions={}, report={},
                message="Unable to assess this photo reliably. Retake a clear, well-lit close-up of one mulberry leaf.")


class LeafClassifierService:
    def __init__(self, base_dir):
        self.base_dir = base_dir
        self.model_sha256 = None
        self.interpreter = None
        self._inference_lock = Lock()
        self.input_index = None
        self.output_index = None
        self.keras_model = None
        self.knowledge_base = {}

        self._load_knowledge_base()
        self._load_model()

    def _load_knowledge_base(self):
        kb_path = os.path.join(self.base_dir, 'knowledge_base', 'leaf_diseases.json')
        if os.path.exists(kb_path):
            with open(kb_path, 'r', encoding='utf-8') as f:
                self.knowledge_base = json.load(f)
        else:
            print(f"[WARN] Leaf knowledge base file not found at {kb_path}")

    def _load_model(self):
        model_dir = os.path.join(self.base_dir, 'model')
        tflite_path = os.path.join(model_dir, 'mulberry_model.tflite')
        keras_path = os.path.join(model_dir, 'mulberry_model.keras')

        if os.path.exists(tflite_path):
            try:
                if TFLITE_AVAILABLE:
                    interp = tflite.Interpreter(model_path=tflite_path, num_threads=1)
                else:
                    import tensorflow as tf
                    interp = tf.lite.Interpreter(model_path=tflite_path)

                interp.allocate_tensors()

                self.input_index = interp.get_input_details()[0]['index']
                self.output_index = interp.get_output_details()[0]['index']

                # Warmup
                dummy = np.zeros((1, 224, 224, 3), dtype=np.float32)
                interp.set_tensor(self.input_index, dummy)
                interp.invoke()
                scores = interp.get_tensor(self.output_index)
                validate_scores(scores)
                self.model_sha256 = hashlib.sha256(Path(tflite_path).read_bytes()).hexdigest()
                self.interpreter = interp
                print("[OK] LeafClassifierService: TFLite model loaded successfully!")
                return
            except Exception as e:
                print(f"[ERROR] LeafClassifierService TFLite load failed: {e}")

        if os.path.exists(keras_path):
            try:
                import tensorflow as tf
                model = tf.keras.models.load_model(keras_path, compile=False)
                validate_scores(model.predict(np.zeros((1, 224, 224, 3), np.float32), verbose=0))
                self.model_sha256 = hashlib.sha256(Path(keras_path).read_bytes()).hexdigest()
                self.keras_model = model
                print("[OK] LeafClassifierService: Keras model loaded successfully!")
                return
            except Exception as e:
                print(f"[ERROR] LeafClassifierService Keras load failed: {e}")

        print("[WARN] LeafClassifierService: No ML model loaded! Fallback predictions will be unavailable unless fixed.")

    @property
    def ready(self):
        return self.interpreter is not None or self.keras_model is not None

    def infer(self, batch):
        if self.interpreter is not None:
            with self._inference_lock:
                self.interpreter.set_tensor(self.input_index, batch)
                self.interpreter.invoke()
                return validate_scores(self.interpreter.get_tensor(self.output_index))
        if self.keras_model is not None:
            return validate_scores(self.keras_model.predict(batch, verbose=0))
        raise RuntimeError("Model engine is not loaded.")

    def predict(self, image_bytes, *, demo=False):
        batch, reason = prepare(image_bytes)
        if reason:
            return retake(reason)
        probs = self.infer(batch).tolist()
        if not demo and uncertain(probs):
            return retake("uncertain")
        max_idx = int(np.argmax(probs))
        predicted_disease = CLASS_NAMES[max_idx]
        confidence = float(probs[max_idx]) * 100.0

        predictions_dict = {
            CLASS_NAMES[i]: round(probs[i] * 100.0, 2) for i in range(len(CLASS_NAMES))
        }

        disease_info = self.knowledge_base.get(predicted_disease, {})

        return {
            'disease': predicted_disease,
            'confidence': round(confidence, 2),
            'predictions': predictions_dict,
            'report': disease_info
        }
