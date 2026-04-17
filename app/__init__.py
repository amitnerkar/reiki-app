from __future__ import annotations

import os
from flask import Flask
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "web.login"


def create_app() -> Flask:
    app = Flask(__name__)

    app.config.update(
        SECRET_KEY=os.getenv("APP_SECRET_KEY", "dev-change-me"),
        SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", "sqlite:///reiki_marketplace.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        BASE_URL=os.getenv("BASE_URL", "http://127.0.0.1:5000"),
        COMMISSION_PCT=float(os.getenv("COMMISSION_PCT", "0.20")),
        CURRENCY=os.getenv("CURRENCY", "INR"),
        # Cloud Tasks / async payouts
        GCP_PROJECT_ID=os.getenv("GCP_PROJECT_ID", ""),
        GCP_LOCATION=os.getenv("GCP_LOCATION", ""),
        CLOUD_TASKS_QUEUE=os.getenv("CLOUD_TASKS_QUEUE", ""),
        TASKS_TARGET_URL=os.getenv("TASKS_TARGET_URL", ""),
        TASKS_SHARED_SECRET=os.getenv("TASKS_SHARED_SECRET", ""),
    )

    db.init_app(app)
    login_manager.init_app(app)

    from .web import bp as web_bp
    from .tasks import bp as tasks_bp

    app.register_blueprint(web_bp)
    app.register_blueprint(tasks_bp)

    # Use Alembic in production. Keep create_all only for local dev.
    with app.app_context():
    	from . import models  # noqa: F401
    return app
