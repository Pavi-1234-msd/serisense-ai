"""Evaluate the shipped classifier using a grouped CSV manifest (see MODEL_CARD.md)."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

import numpy as np

from services.leaf_service import CLASS_NAMES, LeafClassifierService, prepare, uncertain, validate_scores

ROOT = Path(__file__).resolve().parent


def digest(data):
    return hashlib.sha256(data).hexdigest()


def percent(count, total):
    return round(100 * count / total, 2) if total else None


def summarize(rows):
    # Rows are (actual index, predicted index or None, rejection reason or None).
    matrix = np.zeros((3, 3), dtype=int)
    support = Counter()
    reasons = Counter()
    for actual, predicted, reason in rows:
        support[actual] += 1
        if reason:
            reasons[reason] += 1
        else:
            matrix[actual, predicted] += 1
    if any(not support[i] for i in range(3)):
        raise ValueError("Include all three classes in the selected split")
    accepted = int(matrix.sum())
    total = sum(support.values())
    correct = int(matrix.trace())
    classes = {}
    for i, name in enumerate(CLASS_NAMES):
        tp = int(matrix[i, i])
        predicted = int(matrix[:, i].sum())
        classes[name] = dict(support=support[i], retakes=support[i] - int(matrix[i].sum()),
                             precision=percent(tp, predicted), recall=percent(tp, support[i]),
                             f1=percent(2 * tp, support[i] + predicted))
    return dict(total=total, accepted=accepted, coverage=percent(accepted, total),
                accuracy_accepted=percent(correct, accepted), correct_all=percent(correct, total),
                labels=CLASS_NAMES, matrix=matrix.tolist(), classes=classes, retakes=dict(reasons))


def manifest(path, split):
    groups, hashes, selected = {}, set(), []
    with path.open(encoding="utf-8-sig", newline="") as file:
        for line, row in enumerate(csv.DictReader(file), 2):
            group, part = row["group"].strip(), row["split"].strip()
            label = row["label"].strip().lower()
            if not group or part not in ("train", "validation", "test"):
                raise ValueError(f"Missing group or invalid split at line {line}")
            if groups.setdefault(group, part) != part:
                raise ValueError(f"Group crosses splits at line {line}")
            index = [c.lower() for c in CLASS_NAMES].index(label)
            photo = (path.parent / row["path"]).resolve()
            if not photo.is_relative_to(path.parent.resolve()):
                raise ValueError("Images must be inside the dataset directory")
            checksum = digest(photo.read_bytes())
            if checksum in hashes:
                raise ValueError(f"Duplicate photo at line {line}")
            hashes.add(checksum)
            if part == split:
                selected.append((photo, index, checksum))
    return selected, digest("".join(sorted(hashes)).encode())


def evaluate(path, split, compare):
    samples, dataset_hash = manifest(path, split)
    model = LeafClassifierService(str(ROOT))
    if model.interpreter is None:
        raise RuntimeError("Evaluation requires the native TFLite runtime")
    if compare:
        import tensorflow as tf
        keras = tf.keras.models.load_model(ROOT / "model/mulberry_model.keras", compile=False)
    results, durations, differences, errors = [], [], [], []
    for photo, actual, checksum in samples:
        data = photo.read_bytes()
        if digest(data) != checksum:
            raise ValueError("Dataset changed during evaluation")
        start = perf_counter()
        batch, reason = prepare(data)
        predicted = None
        if not reason:
            scores = model.infer(batch)
            predicted = int(scores.argmax())
            if uncertain(scores):
                reason = "uncertain"
        durations.append((perf_counter() - start) * 1000)
        if compare and batch is not None:
            reference = validate_scores(keras.predict(batch, verbose=0))
            differences.append((int(reference.argmax()) != predicted, float(abs(reference - scores).max())))
        results.append((actual, predicted, reason))
        if reason or predicted != actual:
            errors.append(dict(sha256=checksum, actual=CLASS_NAMES[actual],
                               predicted=None if reason else CLASS_NAMES[predicted], reason=reason))
    report = summarize(results)
    report.update(split=split, dataset_sha256=dataset_hash, manifest_sha256=digest(path.read_bytes()),
                  model_sha256=digest((ROOT / "model/mulberry_model.tflite").read_bytes()),
                  latency_ms_p50_p95=np.percentile(durations, [50, 95]).tolist(), errors=errors)
    if differences:
        report["keras_comparison"] = dict(compared=len(differences), mismatches=sum(x[0] for x in differences),
                                          maximum_delta=max(x[1] for x in differences),
                                          sha256=digest((ROOT / "model/mulberry_model.keras").read_bytes()))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--split", choices=("validation", "test"), default="validation")
    parser.add_argument("--compare-keras", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.manifest, args.split, args.compare_keras)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2, allow_nan=False)
