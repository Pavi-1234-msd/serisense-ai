import math
from flask import Blueprint, request, jsonify, current_app, g
from middleware.auth import firebase_auth_required
from firebase.firestore_service import (
    save_climate_check_firestore,
    get_user_climate_checks_firestore
)

climate_bp = Blueprint('climate', __name__)

@climate_bp.route('/check', methods=['POST'])
@firebase_auth_required
def check_climate():
    try:
        uid = g.uid
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(success=False, message='A JSON object is required.'), 400

        stage = data.get('stage')
        if not isinstance(stage, str) or stage not in current_app.config['CLIMATE_SERVICE'].rules:
            return jsonify(success=False, message='Select a valid rearing stage.'), 400
        if any(isinstance(data.get(key), bool) for key in ('temperature', 'humidity')):
            return jsonify(success=False, message='Enter numeric readings.'), 400
        try:
            temperature = float(data.get('temperature'))
            humidity = float(data.get('humidity'))
        except (ValueError, TypeError):
            return jsonify({'success': False, 'message': 'Temperature and humidity must be valid numbers'}), 400

        if not math.isfinite(temperature) or temperature <= 0 or not 0 <= humidity <= 100:
            return jsonify(success=False, message='Check the temperature and humidity range.'), 400

        # Evaluate climate using climate advisory service engine
        climate_service = current_app.config['CLIMATE_SERVICE']
        result = climate_service.evaluate(stage, temperature, humidity)

        # 1. Save to Cloud Firestore users/{uid}/climateChecks/{checkId}
        check_id, firestore_doc = save_climate_check_firestore(uid, result)

        if not check_id:
            return jsonify(success=False, message='Climate check could not be saved. Please retry.'), 503

        result['checkId'] = check_id
        result['id'] = check_id
        result['uid'] = uid
        result['created_at'] = firestore_doc.get('createdAtIso') if firestore_doc else None

        return jsonify({
            'success': True,
            'message': 'Climate status evaluated successfully',
            'data': result
        }), 200

    except Exception:
        current_app.logger.exception('Request failed')
        return jsonify({'success': False, 'message': 'Request failed. Please retry.'}), 500


@climate_bp.route('/history', methods=['GET'])
@firebase_auth_required
def get_climate_history():
    try:
        uid = g.uid
        # Retrieve Firestore climate checks for verified uid only
        history_list = get_user_climate_checks_firestore(uid)

        return jsonify({
            'success': True,
            'history': history_list
        }), 200
    except Exception:
        current_app.logger.exception('Request failed')
        return jsonify({'success': False, 'message': 'Request failed. Please retry.'}), 500

