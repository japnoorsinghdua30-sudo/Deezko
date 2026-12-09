"""Normalize aggregate feeds and fuse independent occupancy signals."""

import math
from dataclasses import dataclass
from datetime import datetime

from .timing import clamp, parse_time, timestamp


@dataclass(frozen=True)
class Source:
    kind: str
    base: float
    half_life: int
    expiry: int
    group: str


SOURCES = {
    "gps": Source("occupancy", 0.60, 10, 25, "presence"),
    "community": Source("occupancy", 0.55, 15, 45, "community"),
    "scanning": Source("occupancy", 0.80, 15, 45, "access"),
    "bookings": Source("demand", 0.80, 0, 0, "bookings"),
    "camera": Source("occupancy", 0.90, 10, 30, "camera"),
    "college_records": Source("occupancy_and_demand", 0.85, 15, 45, "access"),
    "payments": Source("demand", 0.50, 15, 45, "payments"),
    "academic": Source("demand", 0.65, 0, 0, "academic"),
}

CROWD_LEVELS = {
    "very_quiet": 10, "quiet": 25, "moderate": 50, "busy": 75, "extremely_crowded": 95
}
INSTRUMENTS = {"gps", "scanning", "camera", "college_records"}
MIN_COMMUNITY_REPORTERS = 3


@dataclass(frozen=True)
class Observation:
    source: str
    observed_at: datetime
    occupancy: float | None
    coverage: float
    quality: float
    simulated: bool = False
    queue_people: float | None = None
    seats_available: float | None = None
    report_count: int | None = None
    estimated_wait_minutes: float | None = None


def numeric(value, *, minimum=0, maximum=1_000_000):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not minimum <= value <= maximum
    ):
        raise ValueError(f"Expected a number from {minimum} to {maximum}.")
    return float(value)


def scan_occupancy(previous, entries, *, exits=None, window_minutes=15, visit_minutes=25):
    """Estimate stock from a checkpoint and interval flows, in people."""
    if exits is not None:
        return max(0, previous + entries - exits)
    # Assume exponential dwell time and evenly distributed entries during the interval.
    interval = window_minutes / visit_minutes
    survivors = math.exp(-interval)
    return previous * survivors + entries * (-math.expm1(-interval)) / interval


def normalized_metrics(source, metrics):
    """Validate and allowlist aggregate fields before any feed data is persisted."""
    if source not in INSTRUMENTS or not isinstance(metrics, dict):
        raise ValueError("Expected metrics for an aggregate occupancy instrument.")
    if source == "gps":
        clean = {
            "unique_inside": numeric(metrics.get("unique_inside")),
            "participation": numeric(metrics.get("participation"), minimum=0.01, maximum=1),
        }
    elif source == "scanning":
        clean = {
            "previous_people": numeric(metrics.get("previous_people")),
            "entries": numeric(metrics.get("entries")),
        }
        if metrics.get("exits") is not None:
            clean["exits"] = numeric(metrics["exits"])
        else:
            clean["window_minutes"] = numeric(metrics.get("window_minutes", 15), minimum=1, maximum=180)
            clean["visit_minutes"] = numeric(metrics.get("visit_minutes", 25), minimum=1, maximum=720)
    else:
        clean = {"people_count": numeric(metrics.get("people_count"))}
    for field in ("queue_people", "seats_available"):
        if metrics.get(field) is not None and source in {"camera", "college_records"}:
            clean[field] = numeric(metrics[field])
    if set(metrics) - clean.keys():
        raise ValueError("Unexpected aggregate metrics.")
    return clean


def normalize(source, metrics, capacity, observed_at, *, coverage=1, quality=1, simulated=False):
    metrics = normalized_metrics(source, metrics)
    coverage = numeric(coverage, maximum=1)
    quality = numeric(quality, maximum=1)
    if source == "gps":
        people = metrics["unique_inside"] / metrics["participation"]
        coverage *= metrics["participation"]
    elif source == "scanning":
        people = scan_occupancy(
            metrics["previous_people"], metrics["entries"], exits=metrics.get("exits"),
            window_minutes=metrics.get("window_minutes", 15),
            visit_minutes=metrics.get("visit_minutes", 25),
        )
        if "exits" not in metrics:
            quality *= 0.65
    else:
        people = metrics["people_count"]

    return Observation(
        source, observed_at, clamp(100 * people / capacity) if capacity else None,
        coverage, quality, simulated, metrics.get("queue_people"), metrics.get("seats_available"),
    )


def aggregate_gps(signals, bounds, now, participation):
    """Process consented readings in memory and return aggregate metrics and quality.

    Bounds are south, west, north, east in degrees for a campus-sized rectangle.
    The caller must use short-lived, venue-local keys and discard the readings.
    """
    south, west, north, east = bounds
    if not (-90 < south < north < 90 and -180 <= west < east <= 180):
        raise ValueError("Invalid geofence boundaries.")
    participation = numeric(participation, minimum=0.01, maximum=1)
    latest = {}
    for reading in signals:
        key = reading.get("session_key")
        if reading.get("consent") is not True or not isinstance(key, str) or not key:
            continue
        observed = reading.get("observed_at")
        if not isinstance(observed, datetime) or observed.utcoffset() is None:
            continue
        age = (now - observed).total_seconds()
        if 0 <= age < 600 and (key not in latest or observed >= latest[key]["observed_at"]):
            latest[key] = reading
    if not latest:
        return None

    longitude_scale = 111_000 * math.cos(math.radians((south + north) / 2))
    count, quality_sum = 0, 0.0
    for reading in latest.values():
        try:
            latitude = numeric(reading["latitude"], minimum=-90, maximum=90)
            longitude = numeric(reading["longitude"], minimum=-180, maximum=180)
            uncertainty = numeric(reading["accuracy_m"], maximum=50)
        except (KeyError, ValueError):
            continue
        lat_margin = min(latitude - south, north - latitude) * 111_000
        lon_margin = min(longitude - west, east - longitude) * longitude_scale
        margin = min(lat_margin, lon_margin)
        if margin < -uncertainty:
            quality_sum += 1 - uncertainty / 100  # confidently outside
        elif margin >= uncertainty:
            count += 1
            quality_sum += 1 - uncertainty / 100
    if not quality_sum:
        return None
    return {"unique_inside": count, "participation": participation}, quality_sum / len(latest)


def freshness(source, observed, now):
    age = (now - observed).total_seconds() / 60
    if age < 0 or age >= source.expiry:
        return 0.0
    return 2 ** (-age / source.half_life)


def source_configuration(rows):
    return {
        name: {
            "enabled": bool(rows[name]["enabled"]) if name in rows else True,
            "base_reliability": rows[name]["base_reliability"] if name in rows else source.base,
        }
        for name, source in SOURCES.items()
    }


def weighted_mean(observations, field):
    pairs = [
        (getattr(observation, field), weight)
        for observation, weight in observations
        if getattr(observation, field) is not None and weight > 0
    ]
    return sum(value * weight for value, weight in pairs) / sum(weight for _, weight in pairs) if pairs else None


def fuse(observations, settings, now):
    """Apply base × freshness × coverage × quality, then cap shared feed groups."""
    available, contributions, groups = [], [], {}
    for name, source in SOURCES.items():
        if name not in observations:
            continue
        observation = observations[name]
        setting = settings[name]
        fresh = freshness(source, observation.observed_at, now)
        raw = setting["base_reliability"] * fresh * observation.coverage * observation.quality
        weight = raw if setting["enabled"] else 0
        group = groups.setdefault(source.group, [])
        group.append(weight)
        available.append((observation, weight))
        contributions.append({
            "source": name, "observed_at": timestamp(observation.observed_at),
            "occupancy_pct": observation.occupancy, "base_reliability": setting["base_reliability"],
            "freshness_factor": round(fresh, 6), "coverage_factor": round(observation.coverage, 6),
            "quality_factor": round(observation.quality, 6), "raw_weight": round(raw, 6),
            "enabled": setting["enabled"], "simulated": observation.simulated,
            "report_count": observation.report_count,
        })

    weighted = []
    for (observation, weight), contribution in zip(available, contributions):
        group = groups[SOURCES[observation.source].group]
        if weight:
            weight *= max(group) / sum(group)
        contribution["effective_weight"] = round(weight, 6)
        if not contribution["enabled"]:
            contribution["status"] = "disabled"
        elif observation.source == "community" and observation.report_count < MIN_COMMUNITY_REPORTERS:
            contribution["status"] = "sparse"
        elif not contribution["freshness_factor"] and not weight:
            contribution["status"] = "stale"
        elif not weight:
            contribution["status"] = "insufficient_quality"
        elif observation.occupancy is None:
            contribution["status"] = "queue_only"
        else:
            contribution["status"] = "used"
        if observation.source == "community" and observation.report_count < MIN_COMMUNITY_REPORTERS:
            for key in ("observed_at", "occupancy_pct", "freshness_factor", "quality_factor", "raw_weight"):
                contribution.pop(key)
        weighted.append((observation, weight))

    direct = [(item, weight) for item, weight in weighted if item.occupancy is not None and weight > 0]
    occupancy = weighted_mean(direct, "occupancy")
    if occupancy is not None:
        total = sum(weight for _, weight in direct)
        for (_, weight), contribution in zip(weighted, contributions):
            if contribution["status"] == "used":
                contribution["fused_contribution_pct"] = round(contribution["occupancy_pct"] * weight / total, 4)
    independent = len({SOURCES[item.source].group for item, weight in direct if weight >= 0.1})
    disagreement = (
        math.sqrt(sum(weight * (item.occupancy - occupancy) ** 2 for item, weight in direct)
                  / sum(weight for _, weight in direct))
        if direct else None
    )
    coverage = "Limited"
    if independent >= 3 and disagreement <= 15:
        coverage = "Good"
    elif independent >= 1 and disagreement <= 25:
        coverage = "Moderate"
    return {
        "occupancy": occupancy, "queue_people": weighted_mean(weighted, "queue_people"),
        "seats_available": weighted_mean(weighted, "seats_available"),
        "latest_observation_at": max((item.observed_at for item, _ in direct), default=None),
        "contributions": contributions, "data_coverage": coverage, "disagreement": disagreement,
        "community_wait_minutes": weighted_mean(
            [(item, weight) for item, weight in weighted if item.source == "community"],
            "estimated_wait_minutes",
        ),
    }


def report_accuracy(reported_pct, verified_pct):
    return 1 - abs(reported_pct - verified_pct) / 100


def reporter_reliability(score_sum, verified_count):
    return (2 + score_sum) / (4 + verified_count)


def community_observation(rows, now):
    """Use the most recent report per reporter and a single legacy anonymous report."""
    seen, weighted = set(), []
    for row in rows:
        reporter = row["reporter_hash"]
        if reporter in seen:
            continue
        seen.add(reporter)
        observed = parse_time(row["reported_at"])
        fresh = freshness(SOURCES["community"], observed, now)
        if not fresh:
            continue
        reliability = reporter_reliability(row["score_sum"], row["verified_count"])
        weighted.append((
            Observation(
                "community", observed, CROWD_LEVELS[row["crowd_level"]], 1, reliability,
                bool(row["is_demo"]), row["queue_people"], row["seats_available"],
                estimated_wait_minutes=row["wait_minutes"],
            ),
            fresh * reliability,
        ))
    if not weighted:
        return None

    def aggregate_field(field):
        if sum(getattr(item, field) is not None for item, _ in weighted) < MIN_COMMUNITY_REPORTERS:
            return None
        return weighted_mean(weighted, field)

    count = len(weighted)
    return Observation(
        "community", weighted[0][0].observed_at, aggregate_field("occupancy"),
        min(1, count / 4) if count >= MIN_COMMUNITY_REPORTERS else 0,
        sum(item.quality for item, _ in weighted) / count,
        all(item.simulated for item, _ in weighted), aggregate_field("queue_people"),
        aggregate_field("seats_available"), count, aggregate_field("estimated_wait_minutes"),
    )
