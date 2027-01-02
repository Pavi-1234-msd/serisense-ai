"""Run on the target host before release. No cloud credentials or database required."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import math
from PIL import Image, ImageDraw
from services.leaf_service import LeafClassifierService, CLASS_NAMES


def check():
    classifier = LeafClassifierService(str(Path(__file__).resolve().parent))
    if not classifier.ready:
        raise RuntimeError("No working model runtime. Do not release the leaf service.")
    fixtures = []
    for color in ("forestgreen", "olive", "lime"):
        image = BytesIO()
        fixture = Image.new("RGB", (224, 224), color)
        ImageDraw.Draw(fixture).ellipse((40, 40, 120, 125), fill="darkgreen")
        fixture.save(image, "PNG")
        fixtures.append(image.getvalue())
    expected = [classifier.predict(image, demo=True)["predictions"] for image in fixtures]
    for scores in expected:
        if (set(scores) != set(CLASS_NAMES) or not math.isclose(sum(scores.values()), 100, abs_tol=.03)
                or not all(0 <= value <= 100 for value in scores.values())):
            raise ValueError("Invalid classifier output")
    with ThreadPoolExecutor(max_workers=2) as pool:
        actual = [result["predictions"] for result in pool.map(lambda data: classifier.predict(data, demo=True), fixtures * 3)]
    if actual != expected * 3:
        raise ValueError("Concurrent predictions differed from sequential predictions")
    print("Inference smoke test passed. Synthetic inputs do not measure accuracy.")


if __name__ == "__main__":
    check()
