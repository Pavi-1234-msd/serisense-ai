import os
from flask import Flask, jsonify
from flask_cors import CORS
from flask_jwt_extended import JWTManager

from config import Config
from firebase.firestore_service import get_firestore_db
from threading import Lock
from time import monotonic
from models.database import db
from firebase.firebase_admin import init_firebase_admin
from services.leaf_service import LeafClassifierService
from services.climate_service import ClimateEngineService
from services.silkworm_service import SilkwormService

# Import blueprints
from routes.auth import auth_bp
from routes.leaf import leaf_bp
from routes.climate import climate_bp
from routes.silkworm import silkworm_bp
from routes.dashboard import dashboard_bp
from routes.admin import admin_bp
from routes.batches import batch_bp
from routes.risk import risk_bp

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Initialize Firebase Admin SDK
    try:
        init_firebase_admin()
    except Exception as e:
        print(f"[WARN] App startup: Firebase Admin SDK initialization check: {e}")

    defaults = 'https://serisense-ai.vercel.app,http://localhost:3000,http://127.0.0.1:3000'
    origins = [origin.strip().rstrip('/') for origin in
               (os.getenv('ALLOWED_ORIGINS') or defaults).split(',')
               if origin.strip() and '*' not in origin]
    # Keep the deployed farmer frontend available with legacy wildcard or empty settings.
    if 'https://serisense-ai.vercel.app' not in origins and os.getenv('RENDER_SERVICE_ID'):
        origins.append('https://serisense-ai.vercel.app')
    CORS(app, origins=origins or defaults.split(','), always_send=False, allow_headers=[
        'Content-Type', 'Authorization', 'ngrok-skip-browser-warning', 'X-Requested-With'
    ])

    @app.errorhandler(413)
    def too_large(error):
        return jsonify(success=False, message='Image exceeds the upload limit.'), 413

    @app.errorhandler(500)
    def internal_server_error(e):
        return jsonify({
            'success': False,
            'message': 'Internal Server Error. Please review server application logs.'
        }), 500

    # Initialize extensions
    db.init_app(app)
    jwt = JWTManager(app)

    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        return jsonify({
            'success': False,
            'message': 'Session expired. Please log in again.'
        }), 401

    @jwt.unauthorized_loader
    def missing_token_callback(error):
        return jsonify({
            'success': False,
            'message': 'Authentication token is missing'
        }), 401

    # Instantiate Core Intelligence Services
    base_dir = os.path.abspath(os.path.dirname(__file__))
    app.config['LEAF_SERVICE'] = LeafClassifierService(base_dir)
    app.config['CLIMATE_SERVICE'] = ClimateEngineService(base_dir)
    app.config['SILKWORM_SERVICE'] = SilkwormService(base_dir)

    # Register Blueprints
    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(leaf_bp, url_prefix='/api/leaf')
    app.register_blueprint(climate_bp, url_prefix='/api/climate')
    app.register_blueprint(silkworm_bp, url_prefix='/api/silkworm')
    app.register_blueprint(dashboard_bp, url_prefix='/api/dashboard')
    app.register_blueprint(batch_bp, url_prefix='/api/batches')
    app.register_blueprint(admin_bp, url_prefix='/api/admin')
    app.register_blueprint(risk_bp, url_prefix='/api/risk')

    # Liveness is cheap and independent of the database and inference runtime.
    @app.get('/api/live')
    def live():
        return jsonify(status='alive')

    probe_lock = Lock()
    probe = {'expires': 0, 'connected': False}

    @app.get('/api/health')
    def health():
        # Bound read traffic across clients. A missing probe document is fine.
        with probe_lock:
            if monotonic() >= probe['expires']:
                try:
                    get_firestore_db().collection('_health').document('ready').get(
                        timeout=3, retry=None)
                    probe['connected'] = True
                except Exception as exc:
                    app.logger.warning('Firestore readiness failed (%s)', type(exc).__name__)
                    probe['connected'] = False
                probe['expires'] = monotonic() + (60 if probe['connected'] else 10)
        connected = probe['connected']
        model_ready = app.config['LEAF_SERVICE'].ready
        ready = connected and model_ready
        return jsonify(status='healthy' if ready else 'degraded',
                       app='SeriSense AI Backend', version='1.1.0',
                       revision=os.getenv('RENDER_GIT_COMMIT', '')[:12],
                       inference='tflite' if app.config['LEAF_SERVICE'].interpreter is not None
                       else ('keras' if model_ready else 'unavailable'),
                       database='Connected' if connected else 'Unavailable',
                       model_ready=model_ready), 200 if ready else 503

    # Create tables automatically on startup
    with app.app_context():
        db.create_all()

    return app

app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)