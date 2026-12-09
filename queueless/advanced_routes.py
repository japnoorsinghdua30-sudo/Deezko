"""Versioned routes for bookings, scenarios, redistribution, and insights."""

import sqlite3
from datetime import timedelta

from flask import Blueprint, current_app, request
from werkzeug.exceptions import RequestEntityTooLarge

from .db import configured_venues, demo_enabled, get_db
from .services.advanced_inputs import (
    CAMPUS, SLOT, InvalidInput, identifier, integer, number, object_value, window,
)
from .routes import forecast_as_of, now_utc as core_now, read_forecast
from .services.advanced_insights import analytics, forecast_alerts, sports_alerts
from .services.integrated_scenarios import ForecastAdapter
from .services.redistribution import occupancy_counts, parse_visits, redistribute
from .services.scenarios import parse_adjustments, simulate, visit_plan
from .services.sports_bookings import (
    DEFAULT_ACTIVITIES, DEFAULT_HOURS, HORIZON_DAYS, SPORTS_VENUE, BookingConflict, BookingNotFound,
    availability, booking_date, cancel_booking, create_booking, future_booking_demand,
    new_owner_token, owned_bookings, owner_hash,
)

advanced = Blueprint("advanced", __name__, url_prefix="/api/v1")


class UnknownVenue(ValueError):
    pass


class CoreUnavailable(ValueError):
    pass


def error(code, message, status):
    return {"error": {"code": code, "message": message}}, status


@advanced.errorhandler(InvalidInput)
def bad_request(exc):
    return error("invalid_request", str(exc), 400)


@advanced.errorhandler(UnknownVenue)
@advanced.errorhandler(BookingNotFound)
def not_found(exc):
    code = "unknown_venue" if isinstance(exc, UnknownVenue) else "booking_not_found"
    return error(code, str(exc), 404)


@advanced.errorhandler(CoreUnavailable)
def unavailable(exc):
    return error("core_unavailable", str(exc), 503)


@advanced.errorhandler(sqlite3.OperationalError)
def database_unavailable(exc):
    current_app.logger.error("Advanced database operation failed: %s", exc)
    return error("database_unavailable", "The advanced data store is temporarily unavailable.", 503)


@advanced.errorhandler(BookingConflict)
def booking_conflict(exc):
    return error("booking_conflict", str(exc), 409)


@advanced.errorhandler(RequestEntityTooLarge)
def body_too_large(_exc):
    return error("invalid_request", "The request body exceeds the size limit.", 413)


def body():
    limit = request.max_content_length
    request.max_content_length = min(limit, 512 * 1024) if limit is not None else 512 * 1024
    return object_value(request.get_json(silent=True), "Request body")


def get_venue(slug):
    venue = configured_venues(get_db(), slug=slug)
    if venue is None:
        raise UnknownVenue("The venue was not found.")
    return venue


def now_utc():
    clock = current_app.config.get("ADVANCED_CLOCK")
    return clock() if clock else core_now()


def core_adapter():
    if "ADVANCED_CORE_ADAPTER" in current_app.config:
        return current_app.config["ADVANCED_CORE_ADAPTER"]
    return ForecastAdapter(get_db(), now_utc(), read_forecast, forecast_as_of)


def require_demo_bookings():
    if not demo_enabled(get_db()):
        raise DemoUnavailable("Simulated bookings are available only in a demo database.")


class DemoUnavailable(ValueError):
    pass


@advanced.errorhandler(DemoUnavailable)
def demo_unavailable(exc):
    return error("demo_unavailable", str(exc), 409)


def booking_settings():
    return (
        current_app.config.get("DEMO_SPORTS_ACTIVITIES", DEFAULT_ACTIVITIES),
        current_app.config.get("DEMO_SPORTS_HOURS", DEFAULT_HOURS),
    )


def bearer():
    header = request.headers.get("Authorization")
    if header is None:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise InvalidInput("Use a demo booking bearer token in Authorization.")
    return owner_hash(token)


@advanced.after_request
def disable_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@advanced.get("/bookings")
def list_bookings():
    require_demo_bookings()
    owner = bearer()
    now = now_utc()
    venue = get_venue(SPORTS_VENUE)
    activities, hours = booking_settings()
    today = now.astimezone(CAMPUS).date()
    date_value = booking_date(request.args.get("date", today.isoformat()))
    available = availability(get_db(), venue, activities, hours, date_value, now)
    return {
        **available, "venue_id": SPORTS_VENUE, "simulated": True,
        "reservation_dates": [(today + timedelta(days=i)).isoformat() for i in range(HORIZON_DAYS)
                              if (today + timedelta(days=i)).weekday() in hours],
        "bookings": owned_bookings(get_db(), venue["id"], owner, now) if owner else [],
    }


@advanced.post("/bookings")
def add_booking():
    require_demo_bookings()
    data = body()
    if data.get("venue_id", SPORTS_VENUE) != SPORTS_VENUE:
        raise InvalidInput("Demo bookings are only available at sports-block.")
    activity = identifier(data.get("activity"), "activity")
    starts_at, ends_at = window(data, "starts_at", "ends_at", on_grid=False)
    size = integer(data.get("party_size", 1), "party_size")
    owner = bearer()
    token = None if owner else new_owner_token()
    if token:
        owner = owner_hash(token)
    booking = create_booking(
        get_db(), get_venue(SPORTS_VENUE), *booking_settings(), owner, activity,
        starts_at, ends_at, size, now_utc(),
    )
    response = {"booking": booking, "venue_id": SPORTS_VENUE, "simulated": True}
    if token:
        response["owner_token"] = token
    return response, 201


@advanced.delete("/bookings/<int:booking_id>")
def remove_booking(booking_id):
    require_demo_bookings()
    integer(booking_id, "booking id", 1, 2**63 - 1)
    owner = bearer()
    if owner is None:
        return error("booking_owner_required", "A demo booking bearer token is required.", 401)
    venue = get_venue(SPORTS_VENUE)
    booking = cancel_booking(get_db(), venue["id"], booking_id, owner, now_utc())
    return {"booking": booking, "venue_id": SPORTS_VENUE, "simulated": True}


@advanced.post("/simulations")
def run_simulation():
    data = body()
    venue_id = identifier(data.get("venue_id"), "venue_id")
    start, end = window(data)
    events = parse_adjustments(data.get("adjustments"), venue_id)
    plan = visit_plan(object_value(data["visit"], "visit")) if "visit" in data else None
    if plan and not start <= plan[0] < plan[1] <= end:
        raise InvalidInput("The visit window must be inside the simulation window.")
    venue = get_venue(venue_id)
    for event_venue in ({event.affected_venue for event in events}
                        | {event.receiving_venue for event in events if event.receiving_venue}) - {venue_id}:
        get_venue(event_venue)
    core = core_adapter()
    if core is None:
        raise CoreUnavailable("Forecast and visit planning are awaiting the core adapter.")
    connection = get_db()
    with connection:
        connection.execute("BEGIN")
        return simulate(core, venue, start, end, events, plan)


@advanced.post("/redistribute")
def run_redistribution():
    data = body()
    venue_id = identifier(data.get("venue_id"), "venue_id")
    start, end = window(data)
    count = (end - start) // SLOT
    background = occupancy_counts(data.get("background_occupancy"), count)
    visits = parse_visits(data.get("visits"), start, end)
    supplied_capacity = integer(data["capacity"], "capacity") if "capacity" in data else None
    supplied_rate = (
        number(data["service_rate_per_minute"], "service_rate_per_minute", 0.001, 100_000)
        if "service_rate_per_minute" in data else None
    )

    venue = get_venue(venue_id)
    capacity = supplied_capacity if supplied_capacity is not None else venue["capacity"]
    if venue["capacity"] is not None and capacity > venue["capacity"]:
        raise InvalidInput("Capacity cannot exceed the configured venue capacity.")
    if capacity is None:
        raise InvalidInput("A capacity is required when the venue has no configured capacity.")
    rate = supplied_rate if supplied_rate is not None else venue["service_rate_per_minute"]
    reserved = [0] * count
    if venue_id == SPORTS_VENUE and demo_enabled(get_db()):
        activities, _ = booking_settings()
        demand = future_booking_demand(get_db(), venue["id"], start, end, activities)
        reserved = [slot["reserved_places"] for slot in demand]
    return {
        "venue_id": venue_id, "simulated": True,
        **redistribute(start, end, capacity, rate, background, reserved, visits),
    }


@advanced.get("/analytics")
def get_analytics():
    now = now_utc()
    start, end = (
        window(request.args, on_grid=False)
        if "start" in request.args or "end" in request.args else (now - timedelta(days=7), now)
    )
    return analytics(get_db(), start, end, now, core_adapter())


@advanced.get("/notifications")
def get_notifications():
    seen = request.args.getlist("seen")
    if len(seen) > 100 or any(len(value) > 200 for value in seen):
        raise InvalidInput("Provide at most 100 seen notification IDs, each up to 200 characters.")
    plan = plan_venue = None
    if any(key in request.args for key in ("venue_id", "earliest_arrival", "finish_by", "visit_minutes")):
        plan_venue = identifier(request.args.get("venue_id"), "venue_id")
        minutes = request.args.get("visit_minutes", type=int)
        plan = visit_plan({**request.args, "visit_minutes": minutes})
        get_venue(plan_venue)
    now = now_utc()
    core = core_adapter()
    activities, _ = booking_settings()
    alerts = forecast_alerts(get_db(), core, now, plan_venue, plan)
    if demo_enabled(get_db()):
        alerts.extend(sports_alerts(get_db(), get_venue(SPORTS_VENUE), activities, now))
    seen_ids = set(seen)
    return {
        "notifications": [value for key, value in {item["id"]: item for item in alerts}.items()
                          if key not in seen_ids],
        "forecast_alerts_available": core is not None,
    }
