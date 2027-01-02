# Mulberry leaf classifier

The app runs MobileNetV2 with global pooling, a 128-unit dense layer, dropout and three softmax scores. The input is one 224 × 224 RGB image scaled to [0, 1]. The output indices represent Disease Free leaves, Leaf Rust and Leaf Spot, in that order. The last label is capitalized differently in the app. Scores are model outputs, not calibrated probabilities of correctness. Color checks cannot identify the species or rule out unrelated objects.

The shipped TFLite file has SHA-256 `aa2f4a0eac4e6867a2a6278a4bf7a15030c3413e90628aa95a108a5ebfc8b792`. The companion Keras file has SHA-256 `4058ffde76e5d16071117e55e36b0b5989db6addb5ad61d07fb511a21298c1c6`. Neither file was retrained in this release.

## Evidence and limitations

The supplied Colab notebook used [1,091 original photos](https://www.kaggle.com/datasets/nahiduzzaman13/mulberry-leaf-dataset). It expanded them to 6,011 before splitting 4,810 for training and 1,201 for validation. The reported 98.75% can include related variants across splits. The training head also included batch normalization and a 256-unit dense layer. A smaller export attempted weight transfers while ignoring errors. The exact checkpoint lineage and Keras/TFLite agreement remain unverified. Neither the archived 90.3% nor the notebook figure establishes deployed performance.

The diagnostic used 12 photos per class from the original archive, sampled with Python Random(42) in archive order for each class in sequence. The manifest identifies the exact files. JPEG draft decoding, EXIF orientation and resizing produced the 224 × 224 PNGs used in this check. Four originals exceeded the upload pixel limit. Two discolored leaves informed color filter changes. The sample is development data and must never be reused as an independent test.

| Actual class | Predicted healthy | Rust | Spot |
|---|---:|---:|---:|
| Disease free | 11 | 1 | 0 |
| Rust | 0 | 11 | 1 |
| Spot | 0 | 0 | 12 |

Local LiteRT WASM with a fixed batch of one matched 34 of 36 labels. IMG_1697.JPG and IMG_1590.JPG were high-scoring errors. The default photo checks reject very small, nearly uniform or insufficiently leafy inputs. A top score below 40% or a gap below five percentage points requests a retake. These are provisional safeguards. Demo requests can show uncertain results and never write history. Rejected user photos do not create assessments.

## Reproduce the source diagnostic

From the backend directory, set SOURCE to the extracted dataset directory containing Mulberry Data. Use Pillow 10.2.0. This creates a new diagnostic folder outside the repository.

```python
import csv, hashlib, os
from pathlib import Path
from PIL import Image, ImageOps
root = Path(os.environ["SOURCE"])
out = root / "diagnostic"
out.mkdir()
with open("model/diagnostic.csv", encoding="utf8") as f, (out / "manifest.csv").open("w", newline="") as dest:
    writer = csv.writer(dest)
    writer.writerow(["path", "label", "group", "split"])
    for index, row in enumerate(csv.DictReader(f)):
        photo = out / f"leaf{index}.png"
        with Image.open(root / row["path"]) as im:
            im.draft("RGB", (640, 640))
            ImageOps.exif_transpose(im).convert("RGB").resize((224, 224)).save(photo)
        assert hashlib.sha256(photo.read_bytes()).hexdigest() == row["png_sha256"]
        writer.writerow([photo.name, row["label"], row["group"], row["split"]])
```

Run `python evaluate_leaf.py /path/to/diagnostic/manifest.csv --output diagnostic.json` on a native LiteRT host. The evaluator uses the backend photo checks. Browser validation and HTTP upload limits are separate. Add `--compare-keras` in an isolated environment with compatible TensorFlow to compare both files on the same inputs.

## Independent evaluation

Use a separate CSV with columns `path,label,group,split`. Include original photos only, group related captures by plant or session, and assign each group to exactly one of train, validation or test before augmenting training data. Supply all split references when available. The evaluator checks duplicate bytes and shared group IDs, but cannot discover unrecorded relationships or missing training references. Verify provenance independently.

Choose thresholds on validation data. Freeze the model, rules and manifest before running `python evaluate_leaf.py /path/to/manifest.csv --split test --output final.json`. Keep results private until reviewed. The matrix counts accepted predictions only. Recall and F1 include retakes as misses. Report coverage alongside accuracy, per-class results, latency and examples of errors. Evaluate unrelated objects and poor-quality images separately. Do not use predictions alone for farm treatment decisions.
