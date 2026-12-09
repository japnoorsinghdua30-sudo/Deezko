import hashlib
import re
import secrets
import sqlite3
from datetime import datetime, timedelta
from functools import wraps

from flask import Blueprint, current_app, jsonify, render_template, request

from . import db
from .db import get_db
from .services.forecast import Forecast
from .services.planning import quiet_windows, recommend
from .services.sources import CROWD_LEVELS, SOURCES, numeric
from .services.timing import MAX_WINDOW, SLOT, UTC, parse_time, slot_ceil, slot_floor, timestamp

api = Blueprint("api", __name__, url_prefix="/api/v1")
pages = Blueprint("pages", __name__)


@api.get("/health")
def health():
    return {"status": "ok"}


@api.get("/venues")
def venues():
    try:
        rows = db.list_venues(get_db())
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


def error(code, message, status):
    return {"error": {"code": code, "message": message}}, status


def core_request(*, admin=False):
    def decorate(handler):
        @wraps(handler)
        def handle(*args, **kwargs):
            if admin:
                expected = current_app.config["ADMIN_TOKEN"]
                if not expected:
                    return error("admin_disabled", "Administrative access is disabled on this instance.", 403)
                supplied = request.headers.get("Authorization", "")
                wanted = f"Bearer {expected}".encode()
                if not secrets.compare_digest(supplied.encode(), wanted):
                    return error("forbidden", "A valid administrative token is required.", 403)
            try:
                return handler(*args, **kwargs)
            except (ValueError, OverflowError) as exc:
                return error("invalid_request", str(exc), 400)
            except sqlite3.OperationalError:
                current_app.logger.exception("Could not complete the core database operation")
                return error("database_unavailable", "The QueueLess database is temporarily unavailable.", 503)
        return handle
    return decorate


def now_utc():
    clock = current_app.config.get("CLOCK")
    return (clock() if clock else datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)


def forecast_as_of(start, now):
    return now if start >= slot_floor(now) else start


def get_body():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ValueError("Send a JSON object.")
    return payload


def integer(value, name, minimum=0, maximum=1_440):
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer from {minimum} to {maximum}.")
    return value


def validate_window(start, end):
    if not start < end <= start + MAX_WINDOW:
        raise ValueError("The end must be after the start and no more than seven days later.")


def query_window():
    start, end = parse_time(request.args.get("start")), parse_time(request.args.get("end"))
    validate_window(start, end)
    if start != slot_floor(start) or end != slot_floor(end):
        raise ValueError("Start and end must be on 15-minute boundaries.")
    return start, end


def unknown_venue():
    return error("unknown_venue", "The venue was not found.", 404)


def read_forecast(connection, venue, start, end, as_of, *, include_events=True):
    # Load enough booking and opening data to compute wait beyond the last chart slot.
    rows = db.load_forecast_inputs(
        connection, venue["id"], min(start, slot_floor(as_of)), end + timedelta(hours=2), as_of,
    )
    if not include_events:
        rows["events"] = []
    return Forecast(venue, rows, as_of, recent_weight=current_app.config["RECENT_WEIGHT"])


@api.get("/venues/<venue_id>/forecast")
@core_request()
def venue_forecast(venue_id):
    start, end = query_window()
    connection = get_db()
    with connection:
        connection.execute("BEGIN")
        venue = db.configured_venues(connection, slug=venue_id)
        if venue is None:
            return unknown_venue()
        forecast = read_forecast(connection, venue, start, end, forecast_as_of(start, now_utc()))
    return {"venue_id": venue_id, "slot_minutes": 15, "slots": forecast.slots(start, end)}


@api.get("/venues/<venue_id>/current")
@core_request()
def current_occupancy(venue_id):
    now = now_utc()
    start = slot_floor(now)
    connection = get_db()
    with connection:
        connection.execute("BEGIN")
        venue = db.configured_venues(connection, slug=venue_id)
        if venue is None:
            return unknown_venue()
        forecast = read_forecast(connection, venue, start, start + SLOT, now)
    return {"venue_id": venue_id, "as_of": timestamp(now), **forecast.slot(start, current=True)}


@api.get("/dashboard")
@core_request()
def dashboard():
    now = now_utc()
    start = slot_floor(now)
    threshold = numeric(float(request.args.get("threshold_pct", 50)), maximum=100)
    end = start + timedelta(hours=8)
    connection = get_db()
    entries = []
    with connection:
        connection.execute("BEGIN")
        for venue in db.configured_venues(connection):
            forecast = read_forecast(connection, venue, start, end, now)
            current = forecast.slot(start, current=True)
            queue = current.get("queue", {})
            wait = current["estimated_wait_minutes"]
            activity = current["default_visit_minutes"]
            duration = wait + queue["preparation_minutes"] + activity if wait is not None and activity else None
            if duration is not None and not forecast.is_open(now, now + timedelta(minutes=duration)):
                duration = None
            entries.append({
                "id": venue["slug"], "name": venue["name"], "capacity": venue["capacity"],
                "service_rate_per_minute": venue["service_rate_per_minute"], "current": current,
                "default_total_visit_minutes": duration,
                "default_finish_at": timestamp(now + timedelta(minutes=duration)) if duration is not None else None,
                "quiet_windows": quiet_windows(forecast.slots(start, end), threshold, now),
            })
        demo = db.demo_enabled(connection)
    return {
        "as_of": timestamp(now), "slot_minutes": 15, "demo": demo,
        "threshold_pct": threshold, "venues": entries,
    }


@api.post("/visits/recommend")
@core_request()
def recommend_visit():
    payload = get_body()
    slug = payload.get("venue_id")
    if not isinstance(slug, str) or not slug:
        raise ValueError("venue_id is required.")
    earliest = parse_time(payload.get("earliest_arrival"))
    deadline = parse_time(payload.get("finish_by"))
    validate_window(earliest, deadline)
    duration = integer(payload.get("visit_minutes"), "visit_minutes", 1)
    outbound = integer(payload.get("outbound_travel_minutes", 0), "outbound_travel_minutes")
    returning = integer(payload.get("return_travel_minutes", 0), "return_travel_minutes")
    maximum = payload.get("max_wait_minutes")
    if maximum is not None:
        maximum = integer(maximum, "max_wait_minutes")
    connection = get_db()
    with connection:
        connection.execute("BEGIN")
        venue = db.configured_venues(connection, slug=slug)
        if venue is None:
            return unknown_venue()
        start = slot_ceil(earliest + timedelta(minutes=outbound))
        forecast = read_forecast(connection, venue, min(start, deadline), deadline, forecast_as_of(start, now_utc()))
    return {
        "venue_id": slug,
        **recommend(forecast, earliest, deadline, duration, outbound, returning, maximum),
    }


@api.get("/venues/<venue_id>/quiet-windows")
@core_request()
def venue_quiet_windows(venue_id):
    start, end = query_window()
    threshold = numeric(float(request.args.get("threshold_pct", 50)), maximum=100)
    now = now_utc()
    connection = get_db()
    with connection:
        connection.execute("BEGIN")
        venue = db.configured_venues(connection, slug=venue_id)
        if venue is None:
            return unknown_venue()
        forecast = read_forecast(connection, venue, start, end, forecast_as_of(start, now))
    slots = forecast.slots(start, end)
    return {
        "venue_id": venue_id, "slot_minutes": 15, "threshold_pct": threshold,
        "windows": quiet_windows(slots, threshold, now),
    }


@api.get("/sources")
@core_request()
def source_status():
    slug = request.args.get("venue_id")
    connection = get_db()
    if slug is None:
        settings = db.get_sources(connection)
        return {"sources": [{"source": name, "kind": SOURCES[name].kind, **item} for name, item in settings.items()]}
    now = now_utc()
    start = slot_floor(now)
    with connection:
        connection.execute("BEGIN")
        venue = db.configured_venues(connection, slug=slug)
        if venue is None:
            return unknown_venue()
        forecast = read_forecast(connection, venue, start, start + timedelta(days=1), now)
    return {"venue_id": slug, "as_of": timestamp(now), "sources": forecast.source_status()}


@api.patch("/sources/<source>")
@core_request(admin=True)
def update_source(source):
    if source not in SOURCES:
        return error("unknown_source", "The source was not found.", 404)
    payload = get_body()
    if not payload or payload.keys() - {"enabled", "base_reliability"}:
        raise ValueError("Send enabled, base_reliability, or both.")
    if "enabled" in payload and not isinstance(payload["enabled"], bool):
        raise ValueError("enabled must be a boolean.")
    if "base_reliability" in payload:
        payload["base_reliability"] = numeric(payload["base_reliability"], maximum=1)
    return db.set_source(get_db(), source, **payload)


REPORT_COOKIE = "queueless_reporter"
COOKIE_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def reporter_cookie():
    value = request.cookies.get(REPORT_COOKIE)
    return value if value and COOKIE_TOKEN.fullmatch(value) else None


def reporter_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


@api.get("/check-ins")
@core_request()
def community_feed():
    connection = get_db()
    venue = request.args.get("venue_id")
    if venue is not None and db.configured_venues(connection, slug=venue) is None:
        return unknown_venue()
    response = jsonify(reports=db.community_feed(connection, now_utc(), venue))
    response.headers["Cache-Control"] = "no-store"
    return response


@api.post("/venues/<venue_id>/check-ins")
@core_request()
def check_in(venue_id):
    payload = get_body()
    level = payload.get("crowd_level")
    if not isinstance(level, str) or level not in CROWD_LEVELS:
        raise ValueError("crowd_level must be very_quiet, quiet, moderate, busy, or extremely_crowded.")
    if payload.keys() - {"crowd_level", "queue_length", "estimated_wait_minutes", "seats_available"}:
        raise ValueError("Unexpected check-in fields. Send aggregate observations only.")
    connection = get_db()
    venue = db.configured_venues(connection, slug=venue_id)
    if venue is None:
        return unknown_venue()
    optionals = {}
    for field, ceiling in (
        ("queue_length", 10_000), ("estimated_wait_minutes", 240), ("seats_available", venue["capacity"] or 10_000),
    ):
        value = payload.get(field)
        optionals[field] = None if value is None else integer(value, field, 0, ceiling)

    token = reporter_cookie()
    new_token = None if token else secrets.token_urlsafe(32)
    now = now_utc()
    report_id = db.add_report(
        connection, venue["id"], reporter_hash(token or new_token), level, now,
        queue=optionals["queue_length"], wait=optionals["estimated_wait_minutes"], seats=optionals["seats_available"],
    )
    if report_id is None:
        response = jsonify({"error": {"code": "report_rate_limited", "message": "Wait five minutes between reports for the same venue."}})
        response.headers["Retry-After"] = "300"
        return response, 429

    response = jsonify(id=report_id, venue_id=venue_id, crowd_level=level, reported_at=timestamp(now))
    if new_token:
        response.set_cookie(
            REPORT_COOKIE, new_token, max_age=90 * 24 * 3600, httponly=True, samesite="Strict",
            secure=request.is_secure or current_app.config["REPORT_COOKIE_SECURE"], path="/api/v1",
        )
    response.headers["Cache-Control"] = "no-store"
    return response, 201


@api.get("/reporters/me")
@core_request()
def my_reporter_score():
    token = reporter_cookie()
    score = db.get_reporter_score(get_db(), reporter_hash(token)) if token else {
        "reliability": 0.5, "verified_reports": 0,
    }
    response = jsonify(score)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@api.post("/check-ins/<int:report_id>/evaluations")
@core_request(admin=True)
def evaluate_check_in(report_id):
    report_id = integer(report_id, "report_id", 1, 2**63 - 1)
    payload = get_body()
    observation_id = integer(payload.get("observation_id"), "observation_id", 1, 2**63 - 1)
    result = db.evaluate_report(get_db(), report_id, observation_id, now_utc())
    if result == "already_evaluated":
        return error(result, "This report has already been verified.", 409)
    if result == "invalid_evidence":
        return error(result, "Provide a qualifying independent observation for this report.", 422)
    return {"report_id": report_id, "status": "evaluated"}, 201


@api.post("/demo/reset")
@core_request(admin=True)
def reset_core_demo():
    if not db.reset_demo(get_db()):
        return error("demo_unavailable", "This database has no active demo dataset.", 409)
    response = jsonify(status="reset", demo=True)
    response.delete_cookie(REPORT_COOKIE, path="/api/v1")
    response.headers["Cache-Control"] = "no-store"
    return response
