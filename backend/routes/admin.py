from flask import Blueprint, jsonify, current_app
from services.leaf_service import CLASS_NAMES
from middleware.auth import admin_required
from firebase.firestore_service import get_admin_overview_stats_firestore

admin_bp = Blueprint('admin', __name__)

@admin_bp.route('/stats', methods=['GET'])
@admin_required
def get_admin_stats():
    """
    Modernized Admin Overview Statistics.
    Protected by @admin_required (validates Firebase ID token & server-side Firestore role == 'ADMIN').
    Aggregates metrics directly from Cloud Firestore collections.
    """
    try:
        overview = get_admin_overview_stats_firestore()
        return jsonify({
            'success': True,
            'stats': overview.get('stats', {}),
            'recent_farmers': overview.get('recent_farmers', [])
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': 'Failed to retrieve admin statistics.'
        }), 500


@admin_bp.route('/model-metrics', methods=['GET'])
def get_model_metrics():
    """Retain the dashboard response shape without substituting training scores."""
    service = current_app.config['LEAF_SERVICE']
    metrics = {
        'verified': False,
        'evaluation_status': 'independent_test_pending',
        'model_sha256': service.model_sha256,
        'model_name': 'MobileNetV2 (Transfer Learning)',
        'architecture': 'MobileNetV2 → GlobalAveragePooling2D → Dense(128) → Dropout(0.3) → Dense(3, Softmax)',
        'framework': 'TFLite' if service.interpreter is not None else ('Keras' if service.ready else 'Unavailable'),
        'input_shape': '224 x 224 x 3 (RGB)',
        'dataset': 'Original mulberry dataset before augmentation',
        'dataset_breakdown': {'Disease Free': 440, 'Leaf Rust': 489, 'Leaf Spot': 162},
        'classes': CLASS_NAMES,
        'performance': dict.fromkeys(('accuracy', 'precision', 'recall', 'f1_score',
                                      'initial_lr', 'fine_tune_lr', 'fine_tuned_layers')),
        'confusion_matrix': {
            'labels': ['Disease Free', 'Leaf Rust', 'Leaf Spot'],
            'matrix': [[None] * 3 for _ in range(3)]
        }
    }
    return jsonify(success=True, metrics=metrics)
