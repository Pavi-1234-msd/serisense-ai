from services.batches import scoped
from datetime import datetime, timezone
from services.farm_context import farm_context, HISTORY_LIMIT
import io
from PIL import Image, UnidentifiedImageError
from werkzeug.exceptions import RequestEntityTooLarge
import uuid
from flask import Blueprint, request, jsonify, current_app, g
from middleware.auth import firebase_auth_required
from firebase.firestore_service import (
    save_leaf_prediction_firestore, 
    get_user_leaf_predictions_firestore,
    upload_leaf_image_to_storage,
    get_user_leaf_history_firestore,
    get_user_climate_history_firestore,
    get_user_silkworm_history_firestore
)
from services.leaf_service import InvalidScores
from services.leaf_contextual_advisory import build_contextual_leaf_advisory

leaf_bp = Blueprint('leaf', __name__)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@leaf_bp.route('/predict', methods=['POST'])
@firebase_auth_required
def predict_leaf():
    try:
        uid = g.uid

        if 'image' not in request.files and 'file' not in request.files:
            return jsonify({'success': False, 'message': 'No image file uploaded'}), 400

        file = request.files.get('image') or request.files.get('file')
        if file.filename == '':
            return jsonify({'success': False, 'message': 'No selected image file'}), 400

        if not allowed_file(file.filename):
            return jsonify({'success': False, 'message': 'Invalid file type. Only JPG, JPEG, and PNG are allowed'}), 400

        # Read image bytes
        image_bytes = file.read()
        if len(image_bytes) > current_app.config.get('MAX_CONTENT_LENGTH', 16 * 1024 * 1024):
            return jsonify({'success': False, 'message': 'File size exceeds maximum allowed limit'}), 400

        if not current_app.config['LEAF_SERVICE'].ready:
            return jsonify(success=False, message='Leaf analysis is temporarily unavailable.'), 503

        try:
            with Image.open(io.BytesIO(image_bytes), formats=('JPEG', 'PNG')) as image:
                if image.width * image.height > 40_000_000:
                    return jsonify(success=False, message='Please use a smaller photo.'), 400
                ext = 'png' if image.format == 'PNG' else 'jpeg'
                image.load()
            del image  # Release the decoded upload before EXIF-aware preprocessing.
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            return jsonify(success=False, is_invalid=True, message='Upload a readable JPEG or PNG.'), 400

        saved_filename = f"leaf_{uuid.uuid4().hex[:12]}.{ext}"
        # Classify image using leaf classifier service (MobileNetV2 / TFLite)
        classifier_service = current_app.config['LEAF_SERVICE']
        demo = request.form.get('demo') == 'true'
        try:
            result = classifier_service.predict(image_bytes, demo=demo)
        except InvalidScores:
            current_app.logger.error("Invalid leaf model scores")
            return jsonify(success=False, message="Leaf analysis is temporarily unavailable."), 503

        if result.get('is_invalid'):
            return jsonify({
                'success': False,
                'is_invalid': True,
                'reason_code': result.get('reason_code'),
                'message': result.get('message', 'Non-mulberry leaf image detected. Please upload a clear photo of a mulberry leaf.')
            }), 400

        # Synthetic examples exercise the same model without becoming farm evidence.
        if demo:
            return jsonify(success=True, data={**result, 'demo': True}), 200

        # 1. Save to Cloud Firestore users/{uid}/leafPredictions/{predictionId}
        storage_path = upload_leaf_image_to_storage(uid, saved_filename, image_bytes, content_type=f"image/{ext}")
        prediction_id, firestore_doc = save_leaf_prediction_firestore(uid, result, saved_filename, storage_path)

        if not prediction_id:
            return jsonify(success=False, message='Prediction could not be saved. Please retry.'), 503

        # Retrieve latest authenticated farm context for g.uid
        contextual_advisory = None
        try:
            climate = get_user_climate_history_firestore(uid, limit=HISTORY_LIMIT)
            silk = get_user_silkworm_history_firestore(uid, limit=HISTORY_LIMIT)
            leaves = get_user_leaf_history_firestore(uid, limit=HISTORY_LIMIT)
            state = firestore_doc or {}
            leaves, climate, silk = (scoped(rows, state) for rows in (leaves, climate, silk))
            if not any(row.get("predictionId") == prediction_id for row in leaves):
                leaves = [{**result, "predictionId": prediction_id,
                           "createdAt": datetime.now(timezone.utc)}, *leaves][:HISTORY_LIMIT]
            latest, events, evidence = farm_context(leaves, climate, silk)
            prior = [event for event in events if event["type"] == "leaf"
                     and event["predictionId"] != prediction_id]
            contextual_advisory = build_contextual_leaf_advisory(
                result, latest["climate"], latest["silkworm"], prior, events
            )
            contextual_advisory["evidence"] = evidence
        except Exception as ctx_err:
            print(f"[WARN] Contextual advisory calculation skipped: {ctx_err}")
            contextual_advisory = None

        # Build response payload preserving all existing contracts
        response_data = {
            'predictionId': prediction_id,
            'batchId': (firestore_doc or {}).get('batchId'),
            'id': prediction_id,
            'uid': uid,
            'disease': result['disease'],
            'confidence': result['confidence'],
            'predictions': result['predictions'],
            'report': result['report'],
            'image_filename': saved_filename,
            'storagePath': storage_path,
            'created_at': firestore_doc.get('createdAtIso') if firestore_doc else None,
            'farm_context': contextual_advisory.get('farm_context') if contextual_advisory else None,
            'contextual_advisory': contextual_advisory
        }

        return jsonify({
            'success': True,
            'message': 'Leaf disease analysis completed successfully',
            'data': response_data
        }), 200

    except RequestEntityTooLarge:
        raise
    except Exception:
        current_app.logger.exception('Request failed')
        return jsonify({'success': False, 'message': 'Request failed. Please retry.'}), 500


@leaf_bp.route('/history', methods=['GET'])
@firebase_auth_required
def get_prediction_history():
    try:
        uid = g.uid
        # Retrieve Firestore predictions for verified uid only
        history_list = get_user_leaf_predictions_firestore(uid)

        return jsonify({
            'success': True,
            'history': history_list
        }), 200
    except Exception:
        current_app.logger.exception('Request failed')
        return jsonify({'success': False, 'message': 'Request failed. Please retry.'}), 500

