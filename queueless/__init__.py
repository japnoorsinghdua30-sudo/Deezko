from pathlib import Path

from flask import Flask

from . import db
from .advanced_routes import advanced
from .routes import api, pages


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATABASE=Path(app.instance_path) / "queueless.sqlite3",
        RECENT_WEIGHT=0.30,
        ADMIN_TOKEN=None,
        REPORT_COOKIE_SECURE=False,
    )
    app.config.from_prefixed_env("QUEUELESS")
    if test_config is not None:
        app.config.update(test_config)

    db.init_app(app)
    app.register_blueprint(api)
    app.register_blueprint(pages)
    app.register_blueprint(advanced)
    return app
