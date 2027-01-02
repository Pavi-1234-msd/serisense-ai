"""Select current evidence without changing the farmer's saved history."""
from datetime import datetime, timedelta, timezone
from math import isfinite

from services.sericulture_risk_engine import CLIMATE_STAGE_ENVELOPES, CONFIDENCE_VERIFICATION_THRESHOLD


# Product defaults for dashboard recency, not biological validity periods.
WINDOW_HOURS = {"climate": 24, "leaf": 168, "silkworm": 168}
HISTORY_LIMIT = 10


def timestamp(row):
    value = row.get("createdAt") or row.get("createdAtIso") or row.get("created_at")
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime):
        raise ValueError("Missing observation time")
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def number(value):
    return isinstance(value, (int, float)) and isfinite(value) and not isinstance(value, bool)


def usable(kind, row):
    if kind == "climate":
        return (row.get("stage") in CLIMATE_STAGE_ENVELOPES
                and number(row.get("temperature")) and row["temperature"] > 0
                and number(row.get("humidity")) and 0 <= row["humidity"] <= 100)
    if kind == "leaf":
        return (not row.get("demo") and row.get("disease") in ("Leaf Rust", "Leaf Spot", "Disease Free leaves")
                and number(row.get("confidence")) and 0 <= row["confidence"] <= 100)
    top = row.get("topMatch") or row.get("top_match") or {}
    return (isinstance(top, dict) and bool(row.get("predictedDisease") or top.get("name"))
            and number(top.get("match_percentage", row.get("matchPercentage")))
            and 0 < top.get("match_percentage", row.get("matchPercentage")) <= 100)


def farm_context(leaf, climate, silkworm, *, now=None):
    now = now or datetime.now(timezone.utc)
    latest, events, ages = {}, [], {}
    excluded = {"expired": 0, "invalid": 0}
    for kind, rows in (("leaf", leaf), ("climate", climate), ("silkworm", silkworm)):
        latest[kind] = None
        for row in rows:
            try:
                when = timestamp(row)
                if when > now or not usable(kind, row):
                    raise ValueError("Invalid observation")
            except (TypeError, ValueError, OverflowError, AttributeError):
                excluded["invalid"] += 1
                continue
            if now - when > timedelta(hours=WINDOW_HOURS[kind]):
                excluded["expired"] += 1
                continue
            events.append((when, kind, row))

    recent = []
    for when, kind, row in sorted(events, key=lambda item: item[0], reverse=True):
        if latest[kind] is None:
            latest[kind] = {**row, "createdAtIso": when.isoformat()}
            ages[kind] = int((now - when).total_seconds() // 60)
        status = row.get("status")
        if kind == "leaf":
            status = row["disease"] if row["confidence"] >= CONFIDENCE_VERIFICATION_THRESHOLD else "Uncertain"
        elif kind == "silkworm":
            top = row.get("topMatch") or row.get("top_match") or {}
            status = row.get("predictedDisease") or top.get("name")
        recent.append({"type": kind, "status": status, "disease": row.get("disease"),
                       "createdAt": when.isoformat(), "predictionId": row.get("predictionId")})
    return latest, recent[:5], {"window_hours": WINDOW_HOURS, "age_minutes": ages, "excluded": excluded}
