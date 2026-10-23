"""Пакет веб-приложения «Система выбора алгоритма сжатия для медиаархива»."""

from flask import Flask

from config import Config, ensure_dirs
from extensions import db


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    ensure_dirs(app.config)

    db.init_app(app)

    from models import init_models
    init_models()

    from norel import init_norel
    init_norel(app)

    from auth import bp as auth_bp, init_auth
    from routes.main import bp as main_bp
    from routes.data import bp as data_bp
    from routes.analysis import bp as analysis_bp
    from routes.admin import bp as admin_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(data_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(admin_bp)

    from errors import register_errors
    register_errors(app)

    from context import register_context
    register_context(app)

    init_auth(app)

    with app.app_context():
        db.create_all()
        from seeding import seed_if_empty
        seed_if_empty()

    return app


app = create_app()