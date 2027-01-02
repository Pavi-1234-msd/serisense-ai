from flask import Blueprint, current_app, g, jsonify, request
from firebase_admin import firestore
from firebase.firestore_service import get_firestore_db, history_fields
from middleware.auth import firebase_auth_required
from services.batches import Conflict, change_batch, current

batch_bp = Blueprint("batches", __name__)


@batch_bp.route("", methods=["GET", "POST"])
@firebase_auth_required
def batches():
    try:
        db = get_firestore_db()
        owner = db.collection("users").document(g.uid)
        if request.method == "POST":
            try:
                change_batch(db, owner, request.get_json(silent=True))
            except ValueError as exc:
                return jsonify(success=False, message=str(exc)), 400
            except Conflict:
                return jsonify(success=False, message="The active batch changed. Refresh and retry."), 409
            return jsonify(success=True)
        state = current(owner)
        records = [s.to_dict() for s in owner.collection("rearingBatches").order_by(
            "startedAt", direction=firestore.Query.DESCENDING).stream()]
        return jsonify(success=True, active=state if state.get("batchId") else None, batches=records)
    except Exception:
        current_app.logger.exception("Batch operation failed")
        return jsonify(success=False, message="Batch service temporarily unavailable."), 503


COLLECTIONS = {"leaf": "leafPredictions", "climate": "climateChecks",
               "silkworm": "silkwormDiagnoses", "followup": "followups"}


@batch_bp.get("/records/<kind>")
@firebase_auth_required
def records(kind):
    if kind not in COLLECTIONS:
        return jsonify(success=False), 404
    try:
        collection = get_firestore_db().collection("users").document(g.uid).collection(COLLECTIONS[kind])
        query = collection.order_by("createdAt", direction=firestore.Query.DESCENDING)
        cursor = request.args.get("after")
        if cursor:
            if "/" in cursor or len(cursor) > 256:
                return jsonify(success=False), 400
            anchor = collection.document(cursor).get()
            if not anchor.exists:
                return jsonify(success=False), 400
            query = query.start_after(anchor)
        docs = list(query.limit(51).stream())
        rows = []
        for doc in docs[:50]:
            row = doc.to_dict()
            if hasattr(row.get("createdAt"), "isoformat"):
                row["createdAtIso"] = row["createdAt"].isoformat()
            rows.append(history_fields({**row, "id": doc.id}))
        return jsonify(success=True, history=rows, next=docs[49].id if len(docs) > 50 else None)
    except Exception:
        current_app.logger.exception("History page failed")
        return jsonify(success=False, message="Could not load records."), 503
