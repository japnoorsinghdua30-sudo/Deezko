"""Simulated reservations backed by the shared venue catalog."""

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .advanced_inputs import CAMPUS, SLOT, InvalidInput, times_between, utc_text

SPORTS_VENUE = "sports-block"
BOOKING_STEP = 2 * SLOT
HORIZON_DAYS = 14
OWNER_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


@dataclass(frozen=True)
class Activity:
    name: str
    capacity: int
    expected_attendance_rate: float | None = None


DEFAULT_ACTIVITIES = {
    "badminton": Activity("Badminton", 4),
    "basketball": Activity("Basketball", 10),
    "table-tennis": Activity("Table tennis", 4),
}
DEFAULT_HOURS = {day: (time(7), time(21)) for day in range(7)}


class BookingConflict(ValueError):
    pass


class BookingNotFound(ValueError):
    pass


def new_owner_token():
    return secrets.token_urlsafe(32)


def owner_hash(token):
    if OWNER_TOKEN.fullmatch(token) is None:
        raise InvalidInput("Invalid demo booking bearer token.")
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def booking_date(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    except (TypeError, ValueError):
        pass
    raise InvalidInput("date must use YYYY-MM-DD.")


def day_bounds(date_value, now, hours):
    today = now.astimezone(CAMPUS).date()
    if not timedelta(0) <= date_value - today < timedelta(days=HORIZON_DAYS):
        raise InvalidInput(f"Booking dates must fall within the next {HORIZON_DAYS} campus dates.")
    period = hours.get(date_value.weekday())
    if period is None:
        return None
    return tuple(datetime.combine(date_value, bound, CAMPUS) for bound in period)


def active_bookings(connection, venue_id, start, end):
    return connection.execute(
        """
        SELECT activity, starts_at, ends_at, party_size FROM demo_sports_bookings
        WHERE venue_id = ? AND cancelled_at IS NULL AND starts_at < ? AND ends_at > ?
        """,
        (venue_id, utc_text(end), utc_text(start)),
    ).fetchall()


def peak_reserved(rows, start, end):
    """Find the peak concurrent party size inside a half-open interval."""
    events = []
    for row in rows:
        opening = max(start, row["starts_at"])
        closing = min(end, row["ends_at"])
        if opening < closing:
            events.extend(((opening, row["party_size"]), (closing, -row["party_size"])))
    peak = concurrent = 0
    for _, delta in sorted(events):
        concurrent += delta
        peak = max(peak, concurrent)
    return peak


def available_places(rows, activity, capacity, facility_capacity, start, end):
    activity_rows = [row for row in rows if row["activity"] == activity]
    start, end = utc_text(start), utc_text(end)
    remaining = capacity - peak_reserved(activity_rows, start, end)
    if facility_capacity is not None:
        remaining = min(remaining, facility_capacity - peak_reserved(rows, start, end))
    return max(0, remaining)


def availability(connection, venue, activities, hours, date_value, now):
    bounds = day_bounds(date_value, now, hours)
    rows = active_bookings(connection, venue["id"], *bounds) if bounds else []
    starts = list(times_between(*bounds, BOOKING_STEP)) if bounds else []
    return {
        "date": date_value.isoformat(),
        "slot_minutes": 30,
        "operating_hours": {"opens_at": utc_text(bounds[0]), "closes_at": utc_text(bounds[1])}
        if bounds else None,
        "activities": [
            {
                "id": key,
                "name": activity.name,
                "capacity": activity.capacity,
                "slots": [
                    {
                        "starts_at": utc_text(start),
                        "ends_at": utc_text(start + BOOKING_STEP),
                        "available_places": available_places(
                            rows, key, activity.capacity, venue["capacity"], start, start + BOOKING_STEP
                        ),
                    }
                    for start in starts if start >= now
                ],
            }
            for key, activity in activities.items()
        ],
    }


BOOKING_COLUMNS = "id, activity, starts_at, ends_at, party_size, cancelled_at"


def owned_bookings(connection, venue_id, owner, now):
    return [
        dict(row) for row in connection.execute(
            f"""
            SELECT {BOOKING_COLUMNS} FROM demo_sports_bookings
            WHERE venue_id = ? AND owner_hash = ? AND ends_at > ?
            ORDER BY starts_at, id
            """,
            (venue_id, owner, utc_text(now)),
        )
    ]


def create_booking(connection, venue, activities, hours, owner, activity, start, end, size, now):
    if activity not in activities:
        raise InvalidInput("Unknown sports activity.")
    capacity = activities[activity].capacity
    if size > capacity:
        raise InvalidInput("Party size exceeds the activity capacity.")
    bounds = day_bounds(start.astimezone(CAMPUS).date(), now, hours)
    if bounds is None or not bounds[0] <= start < end <= bounds[1] or start < now:
        raise InvalidInput("Bookings must be in the future and within operating hours.")
    if any((point - bounds[0]) % BOOKING_STEP for point in (start, end)):
        raise InvalidInput("Booking times must align with the 30-minute booking grid.")

    with connection:
        connection.execute("BEGIN IMMEDIATE")
        venue_capacity = connection.execute(
            "SELECT capacity FROM venues WHERE id = ?", (venue["id"],)
        ).fetchone()["capacity"]
        conflict = connection.execute(
            """
            SELECT 1 FROM demo_sports_bookings WHERE owner_hash = ? AND venue_id = ?
            AND cancelled_at IS NULL AND starts_at < ? AND ends_at > ? LIMIT 1
            """,
            (owner, venue["id"], utc_text(end), utc_text(start)),
        ).fetchone()
        if conflict:
            raise BookingConflict("This demo owner already has an overlapping reservation.")
        rows = active_bookings(connection, venue["id"], start, end)
        if size > available_places(rows, activity, capacity, venue_capacity, start, end):
            raise BookingConflict("There is insufficient capacity for this reservation.")
        cursor = connection.execute(
            """
            INSERT INTO demo_sports_bookings
                (venue_id, owner_hash, activity, starts_at, ends_at, party_size, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (venue["id"], owner, activity, utc_text(start), utc_text(end), size, utc_text(now)),
        )
        return dict(connection.execute(
            f"SELECT {BOOKING_COLUMNS} FROM demo_sports_bookings WHERE id = ?", (cursor.lastrowid,)
        ).fetchone())


def cancel_booking(connection, venue_id, booking_id, owner, now):
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            f"""
            SELECT {BOOKING_COLUMNS} FROM demo_sports_bookings
            WHERE id = ? AND venue_id = ? AND owner_hash = ?
            """,
            (booking_id, venue_id, owner),
        ).fetchone()
        if row is None:
            raise BookingNotFound("Demo booking was not found.")
        booking = dict(row)
        if booking["cancelled_at"] is None:
            if booking["starts_at"] <= utc_text(now):
                raise BookingConflict("A booking can only be cancelled before it starts.")
            booking["cancelled_at"] = utc_text(now)
            connection.execute(
                "UPDATE demo_sports_bookings SET cancelled_at = ? WHERE id = ?",
                (booking["cancelled_at"], booking_id),
            )
        return booking


def future_booking_demand(connection, venue_id, start, end, activities):
    """Read current reservations for each quarter-hour, independent of the core forecast."""
    rows = active_bookings(connection, venue_id, start, end)
    by_key = {key: [] for key in sorted(activities)}
    for row in rows:
        by_key.setdefault(row["activity"], []).append(row)
    result = []
    for slot in times_between(start, end):
        opening, closing = utc_text(slot), utc_text(slot + SLOT)
        by_activity = {}
        for key, activity_rows in by_key.items():
            places = peak_reserved(activity_rows, opening, closing)
            settings = activities.get(key)
            rate = settings.expected_attendance_rate if settings else None
            by_activity[key] = {
                "reserved_places": places,
                "expected_attendance": 0 if places == 0 else None if rate is None else places * rate,
            }
        result.append({
            "starts_at": opening,
            "reserved_places": peak_reserved(rows, opening, closing),
            "activities": by_activity,
        })
    return result
