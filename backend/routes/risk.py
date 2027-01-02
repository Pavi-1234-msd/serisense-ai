from services.batches import current, scoped
from firebase.firestore_service import get_firestore_db
from datetime import datetime, timezone
from services.farm_context import farm_context, HISTORY_LIMIT
from flask import Blueprint, jsonify, current_app, g
from middleware.auth import firebase_auth_required
from firebase.firestore_service import (
    get_user_leaf_history_firestore,
    get_user_climate_history_firestore,
    get_user_silkworm_history_firestore
)
from services.sericulture_risk_engine import SericultureRiskEngine

risk_bp = Blueprint('risk', __name__)

@risk_bp.route('/current', methods=['GET'])
@firebase_auth_required
def get_current_risk():
    """
    Protected endpoint to fetch the current cross-module Sericulture Risk Assessment.
    
    Security:
    - Requires valid Firebase Bearer token.
    - Verified UID is retrieved strictly from g.uid (Firebase Admin SDK).
    - Client-supplied UIDs in query or body are strictly discarded.
    
    Data Integrity:
    - Retrieves authoritative Firestore records for g.uid only.
    - If insufficient data exists, returns status='INSUFFICIENT_DATA' without fabricating risk.
    """
    try:
        uid = g.uid

        state = current(get_firestore_db().collection("users").document(uid))
        # Fetch recent records for the authenticated farmer
        leaf_history = get_user_leaf_history_firestore(uid, limit=HISTORY_LIMIT)
        climate_history = get_user_climate_history_firestore(uid, limit=HISTORY_LIMIT)
        silkworm_history = get_user_silkworm_history_firestore(uid, limit=HISTORY_LIMIT)

        latest, all_events, evidence = farm_context(
            scoped(leaf_history, state), scoped(climate_history, state), scoped(silkworm_history, state))
        latest_leaf = latest["leaf"]
        latest_climate = latest["climate"]
        latest_silkworm = latest["silkworm"]

        # Evaluate through the pure, deterministic risk engine
        evaluation = SericultureRiskEngine.evaluate(
            leaf_record=latest_leaf,
            climate_record=latest_climate,
            silkworm_record=latest_silkworm,
            historical_events=all_events
        )

        response_payload = {
            "success": True,
            "status": evaluation["status"],
            "risk_level": evaluation["risk_level"],
            "risk_score": evaluation["risk_score"],
            "score_label": evaluation["score_label"],
            "factors": evaluation["factors"],
            "priority_actions": evaluation["priority_actions"],
            "explanation": evaluation["explanation"],
            "rule_ids": evaluation["rule_ids"],
            "current_context": evaluation["current_context"],
            "latest_assessments": {
                "leaf": {
                    "disease": latest_leaf.get('disease') if latest_leaf else None,
                    "confidence": latest_leaf.get('confidence') if latest_leaf else None,
                    "created_at": latest_leaf.get('createdAtIso') if latest_leaf else None
                } if latest_leaf else None,
                "climate": {
                    "stage": latest_climate.get('stage') if latest_climate else None,
                    "temperature": latest_climate.get('temperature') if latest_climate else None,
                    "humidity": latest_climate.get('humidity') if latest_climate else None,
                    "status": latest_climate.get('status') if latest_climate else None,
                    "created_at": latest_climate.get('createdAtIso') if latest_climate else None
                } if latest_climate else None,
                "silkworm": {
                    "predicted_disease": latest_silkworm.get('predictedDisease') if latest_silkworm else None,
                    "match_percentage": latest_silkworm.get('matchPercentage') if latest_silkworm else None,
                    "created_at": latest_silkworm.get('createdAtIso') if latest_silkworm else None
                } if latest_silkworm else None
            },
            "evidence": evidence,
            "batchId": state.get("batchId"),
            "generated_at": datetime.now(timezone.utc).isoformat()
        }

        return jsonify(response_payload), 200

    except Exception:
        current_app.logger.exception('Request failed')
        return jsonify({"success": False, "message": 'Request failed. Please retry.'}), 500
