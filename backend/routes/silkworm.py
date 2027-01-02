import uuid
from flask import Blueprint, request, jsonify, current_app, g
from middleware.auth import firebase_auth_required
from firebase.firestore_service import (
    save_silkworm_diagnosis_firestore,
    get_user_silkworm_history_firestore
)

silkworm_bp = Blueprint('silkworm', __name__)

@silkworm_bp.route('/symptoms', methods=['GET'])
def get_symptoms_list():
    try:
        silkworm_service = current_app.config['SILKWORM_SERVICE']
        symptoms = silkworm_service.get_symptoms()
        return jsonify({
            'success': True,
            'symptoms': symptoms
        }), 200
    except Exception:
        current_app.logger.exception('Request failed')
        return jsonify({'success': False, 'message': 'Request failed. Please retry.'}), 500


@silkworm_bp.route('/diagnose', methods=['POST'])
@firebase_auth_required
def diagnose_silkworm():
    try:
        uid = g.uid
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(success=False, message='A JSON object is required.'), 400
        selected_symptoms = data.get('symptoms', [])

        if not selected_symptoms:
            return jsonify({'success': False, 'message': 'Please select at least one symptom'}), 400

        silkworm_service = current_app.config['SILKWORM_SERVICE']
        known = {item['id'] for item in silkworm_service.get_symptoms()}
        if not isinstance(selected_symptoms, list) or any(
                not isinstance(item, str) or item not in known for item in selected_symptoms):
            return jsonify(success=False, message='Select symptoms from the list.'), 400
        stage = data.get('stage')
        if stage not in (None, '', 'Not sure') and (
                not isinstance(stage, str) or stage not in current_app.config['CLIMATE_SERVICE'].rules):
            return jsonify(success=False, message='Select a valid rearing stage.'), 400
        selected_symptoms = list(dict.fromkeys(selected_symptoms))
        result = silkworm_service.diagnose(selected_symptoms)

        if not result.get('success'):
            return jsonify(result), 400

        diagnosis_id = str(uuid.uuid4())
        top_match = result['top_match']

        # Extract optional context metadata (rearing stage, bed, severity, feeding, env)
        context = {
            'stage': data.get('stage'),
            'rearing_bed': data.get('rearing_bed'),
            'observed_severity': data.get('observed_severity'),
            'onset_timeline': data.get('onset_timeline'),
            'affected_ratio': data.get('affected_ratio'),
            'feeding_behavior': data.get('feeding_behavior'),
            'larval_activity': data.get('larval_activity'),
            'temperature': data.get('temperature'),
            'humidity': data.get('humidity'),
            'bed_condition': data.get('bed_condition'),
            'ventilation': data.get('ventilation')
        }

        # 1. Firestore Save (safely captures diagnosis_id and returns id, doc)
        fs_id, fs_doc = save_silkworm_diagnosis_firestore(
            uid=uid,
            diagnosis_id=diagnosis_id,
            selected_symptoms=selected_symptoms,
            top_match=top_match,
            all_matches=result.get('all_matches', []),
            context=context
        )

        if not fs_id:
            return jsonify(success=False, message='Assessment could not be saved. Please retry.'), 503

        result['diagnosisId'] = fs_id
        result['id'] = fs_id
        result['createdAt'] = fs_doc.get('createdAtIso') if fs_doc else None
        result['context'] = context

        return jsonify({
            'success': True,
            'message': 'Silkworm preliminary diagnosis generated successfully',
            'data': result
        }), 200

    except Exception:
        current_app.logger.exception('Request failed')
        return jsonify({'success': False, 'message': 'Request failed. Please retry.'}), 500


@silkworm_bp.route('/history', methods=['GET'])
@firebase_auth_required
def get_silkworm_history():
    try:
        uid = g.uid
        history = get_user_silkworm_history_firestore(uid)
        return jsonify({
            'success': True,
            'history': history
        }), 200
    except Exception:
        current_app.logger.exception('Request failed')
        return jsonify({'success': False, 'message': 'Request failed. Please retry.'}), 500