"""
SeriSense AI — Leaf Contextual Advisory Service
Builds an explainable, contextual decision-support structure for leaf disease assessments
by combining:
1. MobileNetV2 leaf prediction (class, confidence, distribution)
2. Authoritative authenticated farm context (latest climate, silkworm, and recent leaf history)
3. Deterministic verified sericulture rules (reusing SericultureRiskEngine evaluate logic)
4. Knowledge-base guidance without modifying models or inventing probabilities/dosages.
"""

from typing import Dict, Any, Optional, List
from services.sericulture_risk_engine import SericultureRiskEngine, CONFIDENCE_VERIFICATION_THRESHOLD

def build_contextual_leaf_advisory(
    leaf_result: Dict[str, Any],
    latest_climate: Optional[Dict[str, Any]] = None,
    latest_silkworm: Optional[Dict[str, Any]] = None,
    recent_leaf_history: Optional[List[Dict[str, Any]]] = None,
    all_events: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """
    Constructs a deterministic, explainable advisory payload combining leaf assessment
    with authenticated farm context and risk evaluation.
    """
    disease = leaf_result.get('disease', 'Disease Free leaves')
    confidence = leaf_result.get('confidence', 0.0)
    report = leaf_result.get('report') or {}

    # Extract farm context details safely
    rearing_stage = None
    climate_status = None
    climate_temp = None
    climate_humidity = None
    climate_time = None

    if latest_climate:
        rearing_stage = latest_climate.get('stage') or latest_climate.get('instar_stage')
        climate_status = latest_climate.get('status')
        climate_temp = latest_climate.get('temperature')
        climate_humidity = latest_climate.get('humidity')
        climate_time = latest_climate.get('createdAtIso') or latest_climate.get('createdAt')

    silkworm_disease = None
    silkworm_status = None
    silkworm_time = None

    if latest_silkworm:
        top_match = latest_silkworm.get('topMatch') or latest_silkworm.get('top_match') or {}
        silkworm_disease = latest_silkworm.get('predictedDisease') or top_match.get('name')
        silkworm_status = silkworm_disease
        silkworm_time = latest_silkworm.get('createdAtIso') or latest_silkworm.get('createdAt')

    recent_leaf_activity = None
    if recent_leaf_history and len(recent_leaf_history) > 0:
        recent_count = len(recent_leaf_history)
        last_disease = recent_leaf_history[0].get('disease')
        recent_leaf_activity = f"{recent_count} recent assessment(s) recorded. Latest prior condition: {last_disease or 'None'}"

    farm_context = {
        "stage": rearing_stage if rearing_stage else "Not available",
        "climate_status": climate_status if climate_status else "Not available",
        "climate_temperature": climate_temp,
        "climate_humidity": climate_humidity,
        "climate_recorded_at": climate_time,
        "latest_silkworm_assessment": silkworm_disease if silkworm_disease else "No recent assessment recorded",
        "silkworm_recorded_at": silkworm_time,
        "recent_leaf_activity": recent_leaf_activity if recent_leaf_activity else "No prior leaf records found"
    }

    # Evaluate holistic risk using existing SericultureRiskEngine
    current_leaf_record = {
        "disease": disease,
        "confidence": confidence
    }
    risk_evaluation = SericultureRiskEngine.evaluate(
        leaf_record=current_leaf_record,
        climate_record=latest_climate,
        silkworm_record=latest_silkworm,
        historical_events=all_events or []
    )

    # Assessment summary distinguishing image model observation
    summary = (f"Top image class: {disease} ({confidence:.2f}% model confidence). "
               "This result requires verification and cannot establish feeding safety.")

    # Priority determination
    priority = "STANDARD_MONITORING"
    if risk_evaluation.get('risk_level') == 'CRITICAL':
        priority = "URGENT_INTERVENTION"
    elif risk_evaluation.get('risk_level') == 'HIGH' or (confidence >= CONFIDENCE_VERIFICATION_THRESHOLD and disease in ['Leaf Rust', 'Leaf Spot']):
        priority = "PRIORITY_ATTENTION"
    elif risk_evaluation.get('risk_level') == 'MODERATE':
        priority = "MODERATE_CAUTION"

    # Action plan structuring
    immediate_actions = []
    farm_management = []
    monitoring = []
    verify_escalate = []

    # Populate from verified knowledge base report if available
    kb_immediate = report.get('immediate_actions') or []
    kb_prevention = report.get('prevention') or []

    if confidence < CONFIDENCE_VERIFICATION_THRESHOLD:
        immediate_actions.append("Retake a clear photo of one leaf in daylight.")
        verify_escalate.append("Confirm the observation before acting on the suggested class.")
    elif disease == 'Disease Free leaves':
        immediate_actions.append("A photo alone cannot confirm feeding safety. Check the leaves and any recent treatments before use.")
        immediate_actions.append("Inspect nearby leaves across the plot as a standard operational sanitation routine.")
        farm_management.extend(kb_prevention if kb_prevention else [
            "Maintain regular basal irrigation; avoid dry spells that weaken foliar resistance.",
            "Apply balanced organic compost and recommended NPK fertilization."
        ])
        monitoring.append("Conduct weekly visual foliage checks across all sectors of your mulberry plot.")
        monitoring.append("Inspect undersides of mature lower leaves where fungal spore activity typically initiates.")
        monitoring.append("Record another assessment if any unexplained yellowing or pinhead discolorations appear.")
        verify_escalate.append("Standard management supported. Consult local sericulture extension officer (CSB/DoS) if unexpected wilting occurs.")
    else:
        immediate_actions.append(f"DO NOT harvest or feed symptomatic {disease} leaves to silkworms.")
        immediate_actions.append("Inspect nearby leaves and adjacent rows for similar visible symptoms.")
        for act in kb_immediate:
            if act not in immediate_actions:
                immediate_actions.append(act)

        farm_management.extend(kb_prevention if kb_prevention else [
            "Prune lower infected foliage and remove fallen debris from the plot.",
            "Avoid overhead irrigation to keep atmospheric humidity around leaves low."
        ])
        monitoring.append("Observe whether similar symptoms appear on additional or newly emerging leaves.")
        monitoring.append("Reassess foliar condition in 2 to 3 days after sanitation or canopy thinning.")
        monitoring.append("Track batch feeding sources and record scan observations in history.")
        verify_escalate.append(
            "Consider verification by a local sericulture or agriculture extension officer if symptoms persist, spread to adjacent plots, or if silkworms show feeding hesitation."
        )

    advisory_payload = {
        "assessment_summary": summary,
        "farm_context": farm_context,
        "priority": priority,
        "actions": {
            "immediate_check": immediate_actions,
            "farm_management": farm_management,
            "monitor": monitoring,
            "verify_escalate": verify_escalate
        },
        "monitoring_checklist": [
            "Inspect nearby leaves for similar visible symptoms",
            "Observe whether symptoms spread to new shoots or adjacent plants",
            "Reassess foliar health if discoloration or spots persist",
            "Record another assessment when conditions change"
        ],
        "verification": (
            "This assessment is based on image classification and available farm records. "
            "It does not replace laboratory or field-expert confirmation."
        ),
        "risk_context": {
            "status": risk_evaluation.get("status"),
            "risk_level": risk_evaluation.get("risk_level"),
            "risk_score": risk_evaluation.get("risk_score"),
            "factors": risk_evaluation.get("factors", []),
            "priority_actions": risk_evaluation.get("priority_actions", []),
            "explanation": risk_evaluation.get("explanation"),
            "disclaimer": "Decision-Support Priority Index — Not a probability"
        }
    }

    # Existing clients read the flat risk fields and current_context.
    current = dict(risk_evaluation.get('current_context') or {})
    if latest_climate:
        current.update(rearing_stage=rearing_stage, climate_status=climate_status,
                       climate_temperature=climate_temp, climate_humidity=climate_humidity)
    if latest_silkworm:
        current['silkworm_disease'] = silkworm_disease
    advisory_payload['current_context'] = current
    for key in ('risk_level', 'risk_score', 'factors', 'priority_actions', 'explanation'):
        advisory_payload[key] = advisory_payload['risk_context'][key]
    return advisory_payload
