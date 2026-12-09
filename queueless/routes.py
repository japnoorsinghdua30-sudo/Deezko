import sqlite3

from flask import Blueprint, current_app, render_template

from .db import get_db

api = Blueprint("api", __name__, url_prefix="/api/v1")
pages = Blueprint("pages", __name__)


@api.get("/health")
def health():
    return {"status": "ok"}


@api.get("/venues")
def venues():
    try:
        rows = get_db().execute(
            """
            SELECT slug AS id, name, capacity, service_rate_per_minute
            FROM venues
            ORDER BY id
            """
        ).fetchall()
    except sqlite3.OperationalError:
        current_app.logger.exception("Could not read the venue catalog")
        return {
            "error": {
                "code": "venue_catalog_unavailable",
                "message": "The venue catalog is temporarily unavailable.",
            }
        }, 503

    return {"venues": [dict(row) for row in rows]}


@pages.get("/")
def index():
    return render_template("index.html")
