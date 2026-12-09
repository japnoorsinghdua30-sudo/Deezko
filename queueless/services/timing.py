import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
CAMPUS = ZoneInfo("Asia/Kolkata")
SLOT = timedelta(minutes=15)
MAX_WINDOW = timedelta(days=7)
RFC3339 = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)")


def parse_time(value):
    if not isinstance(value, str) or not RFC3339.fullmatch(value):
        raise ValueError("Use an RFC 3339 timestamp with seconds and an explicit offset.")
    moment = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    if not 2 <= moment.year <= 9998:
        raise ValueError("Timestamp is outside the supported range.")
    return moment


def timestamp(moment):
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def slot_floor(moment):
    local = moment.astimezone(CAMPUS)
    return local.replace(minute=local.minute // 15 * 15, second=0, microsecond=0).astimezone(UTC)


def slot_ceil(moment):
    boundary = slot_floor(moment)
    return boundary if boundary == moment else boundary + SLOT


def slot_starts(start, end):
    while start < end:
        yield start
        start += SLOT


def campus_key(moment):
    local = moment.astimezone(CAMPUS)
    return local.weekday(), local.hour * 60 + local.minute


def clamp(value, lower=0, upper=100):
    return min(upper, max(lower, value))
