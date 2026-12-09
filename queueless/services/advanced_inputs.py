"""Shared input validation for the advanced services."""

import math
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CAMPUS = ZoneInfo("Asia/Kolkata")
SLOT = timedelta(minutes=15)
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2})?"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


class InvalidInput(ValueError):
    pass


def timestamp(value):
    if not isinstance(value, str) or TIMESTAMP.fullmatch(value) is None:
        raise InvalidInput("Times must be RFC 3339 timestamps with an explicit offset and whole seconds.")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise InvalidInput("Invalid timestamp.") from None


def utc_text(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def grid_time(value):
    result = timestamp(value)
    if result.minute % 15 or result.second:
        raise InvalidInput("Forecast and redistribution slots must start on quarter-hours.")
    return result


def window(data, start_key="start", end_key="end", *, on_grid=True):
    parse = grid_time if on_grid else timestamp
    start, end = parse(data.get(start_key)), parse(data.get(end_key))
    if not timedelta(0) < end - start <= timedelta(days=7):
        raise InvalidInput("The window must be increasing and last at most seven days.")
    return start, end


def times_between(start, end, interval=SLOT):
    for index in range((end - start) // interval):
        yield start + index * interval


def object_value(value, field):
    if not isinstance(value, dict):
        raise InvalidInput(f"{field} must be an object.")
    return value


def array(value, field, limit):
    if not isinstance(value, list) or len(value) > limit:
        raise InvalidInput(f"{field} must be an array with at most {limit} items.")
    return value


def integer(value, field, minimum=1, maximum=100_000):
    if type(value) is not int or not minimum <= value <= maximum:
        raise InvalidInput(f"{field} must be an integer between {minimum} and {maximum}.")
    return value


def number(value, field, minimum, maximum):
    if type(value) not in (int, float) or not minimum <= value <= maximum or not math.isfinite(value):
        raise InvalidInput(f"{field} must be a number between {minimum} and {maximum}.")
    return value


def boolean(value, field):
    if type(value) is not bool:
        raise InvalidInput(f"{field} must be a boolean.")
    return value


def identifier(value, field):
    if not isinstance(value, str) or not value.strip() or len(value) > 100:
        raise InvalidInput(f"{field} must be a nonempty string of at most 100 characters.")
    return value
