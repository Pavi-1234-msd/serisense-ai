import os
from threading import Lock
import io
import json
import numpy as np
from PIL import Image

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

class LeafClassifierService:
    def __init__(self, base_dir):
        self.base_dir = base_dir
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
                if (scores.shape != (1, len(CLASS_NAMES)) or not np.isfinite(scores).all()
                        or not np.isclose(scores.sum(), 1.0, atol=0.001)):
                    raise ValueError("Unexpected model output at startup")
                self.interpreter = interp
                print("[OK] LeafClassifierService: TFLite model loaded successfully!")
                return
            except Exception as e:
                print(f"[ERROR] LeafClassifierService TFLite load failed: {e}")

        if os.path.exists(keras_path):
            try:
                import tensorflow as tf
                self.keras_model = tf.keras.models.load_model(keras_path, compile=False)
                print("[OK] LeafClassifierService: Keras model loaded successfully!")
                return
            except Exception as e:
                print(f"[ERROR] LeafClassifierService Keras load failed: {e}")

        print("[WARN] LeafClassifierService: No ML model loaded! Fallback predictions will be unavailable unless fixed.")

    @property
    def ready(self):
        return self.interpreter is not None or self.keras_model is not None

    def predict(self, image_bytes):
        # Open and preprocess image
        image = Image.open(io.BytesIO(image_bytes)).convert('RGB')
        image = image.resize((224, 224))
        img_array = np.array(image, dtype=np.float32) / 255.0
        img_array = np.expand_dims(img_array, axis=0)

        # Basic foliar validity check (reject non-agricultural objects, portraits, skin tones, blank docs)
        img_np = np.array(image)
        r_chan = img_np[:, :, 0].astype(np.float32)
        g_chan = img_np[:, :, 1].astype(np.float32)
        b_chan = img_np[:, :, 2].astype(np.float32)

        # Human skin tone mask: R > 80, G > 40, B > 20, R > G, G > B, |R-G| > 12
        skin_mask = (r_chan > 80) & (g_chan > 40) & (b_chan > 20) & (r_chan > g_chan) & (g_chan > b_chan) & (np.abs(r_chan - g_chan) > 12)
        skin_ratio = np.mean(skin_mask)

        # Plant leaf green or foliar rust mask
        green_mask = (g_chan > r_chan * 1.02) & (g_chan > b_chan * 1.15) & (g_chan > 35)
        rust_mask = (r_chan > 90) & (g_chan > 75) & (b_chan < 70) & (np.abs(r_chan - g_chan) < 45) & (g_chan > b_chan * 1.3)
        foliar_ratio = np.mean(green_mask | rust_mask)

        if skin_ratio > 0.18 and foliar_ratio < 0.22:
            return {
                'disease': 'Invalid Image',
                'confidence': 0.0,
                'is_invalid': True,
                'message': 'Human portrait or non-plant image detected. Please upload a clear photo of a mulberry leaf.',
                'predictions': {},
                'report': {}
            }

        probs = None
        if self.interpreter is not None:
            with self._inference_lock:
                self.interpreter.set_tensor(self.input_index, img_array)
                self.interpreter.invoke()
                probs = self.interpreter.get_tensor(self.output_index)[0]
        elif self.keras_model is not None:
            probs = self.keras_model.predict(img_array, verbose=0)[0]
        else:
            raise RuntimeError("Model engine is not loaded.")

        # Class scores
        probs = [float(p) for p in probs]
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
