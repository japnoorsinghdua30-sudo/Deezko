"""Aggregate analytics and read-only, deterministic in-app alert rules."""

from collections import defaultdict
from datetime import timedelta

from .advanced_inputs import CAMPUS, SLOT, timestamp, utc_text
from .redistribution import illustrative_comparison
from .sports_bookings import SPORTS_VENUE, active_bookings, available_places


def next_slot(now):
    return now + SLOT - timedelta(
        minutes=now.minute % 15, seconds=now.second, microseconds=now.microsecond
    )


def source_status(latest, now, max_age):
    return {
        "last_signal_at": latest,
        "status": "missing" if latest is None else
                  "recent" if now - timestamp(latest) <= max_age else "stale",
    }


def analytics(connection, start, end, now, core):
    venues = connection.execute("SELECT * FROM venues ORDER BY slug").fetchall()
    next_start = next_slot(now)
    result = []
    for venue in venues:
        venue_id = venue["id"]
        occupancy = [
            dict(row) for row in connection.execute(
                """
                SELECT slot_start AS starts_at, people_count FROM occupancy_samples
                WHERE venue_id = ? AND slot_start >= ? AND slot_start < ? AND slot_start <= ?
                ORDER BY slot_start
                """,
                (venue_id, utc_text(start), utc_text(end), utc_text(now)),
            )
        ]
        patterns = defaultdict(list)
        for item in occupancy:
            campus = timestamp(item["starts_at"]).astimezone(CAMPUS)
            band = campus.replace(minute=campus.minute // 15 * 15)
            patterns[(band.weekday(), band.strftime("%H:%M"))].append(item["people_count"])
        report_counts = dict(connection.execute(
            """
            SELECT crowd_level, count(*) FROM check_ins
            WHERE venue_id = ? AND reported_at >= ? AND reported_at < ? AND reported_at <= ?
            GROUP BY crowd_level
            """,
            (venue_id, utc_text(start), utc_text(end), utc_text(now)),
        ).fetchall())
        latest_sample = connection.execute(
            "SELECT max(slot_start) FROM occupancy_samples WHERE venue_id = ? AND slot_start <= ?",
            (venue_id, utc_text(now)),
        ).fetchone()[0]
        latest_report = connection.execute(
            "SELECT max(reported_at) FROM check_ins WHERE venue_id = ? AND reported_at <= ?",
            (venue_id, utc_text(now)),
        ).fetchone()[0]
        peak = max((item["people_count"] for item in occupancy), default=None)
        queue_slots = core.forecast(venue["slug"], next_start, next_start + 4 * SLOT) if core else []
        result.append({
            "venue_id": venue["slug"],
            "capacity": venue["capacity"],
            "service_rate_per_minute": venue["service_rate_per_minute"],
            "occupancy_samples": occupancy,
            "peak_people": peak,
            "peak_slots": [item["starts_at"] for item in occupancy if item["people_count"] == peak],
            "historical_patterns": [
                {"weekday": weekday, "campus_time": hour, "sample_count": len(counts),
                 "mean_people": round(sum(counts) / len(counts), 2)}
                for (weekday, hour), counts in sorted(patterns.items())
            ],
            "estimated_queue_trend": [
                {key: slot.get(key) for key in (
                    "starts_at", "estimated_queue_people", "estimated_wait_minutes", "is_closed"
                )}
                for slot in queue_slots
            ],
            "community_reports": {level: report_counts.get(level, 0) for level in ("quiet", "moderate", "busy")},
            "source_health": {
                "occupancy_samples": source_status(latest_sample, now, 2 * SLOT),
                "community_reports": source_status(latest_report, now, 4 * SLOT),
            },
        })

    booking_activity = connection.execute(
        """
        SELECT activity, count(*) AS bookings, count(cancelled_at) AS cancelled,
               coalesce(sum(CASE WHEN cancelled_at IS NULL THEN party_size ELSE 0 END), 0) AS reserved_places
        FROM demo_sports_bookings
        JOIN venues ON venues.id = demo_sports_bookings.venue_id
        WHERE venues.slug = ? AND starts_at >= ? AND starts_at < ?
        GROUP BY activity ORDER BY activity
        """,
        (SPORTS_VENUE, utc_text(start), utc_text(end)),
    ).fetchall()
    return {
        "start": utc_text(start), "end": utc_text(end),
        "venues": result, "sports_booking_activity": {"simulated": True, "activities": list(map(dict, booking_activity))},
        "illustrative_optimization_impact": illustrative_comparison(),
        "queue_forecast_available": core is not None,
    }


def forecast_alerts(connection, core, now, plan_venue, plan):
    if core is None:
        return []
    alerts = []
    start = next_slot(now)
    for venue_id in ("college-mess", "brew-bakes", "library"):
        entries = core.forecast(venue_id, start - SLOT, start + 4 * SLOT)
        by_time = {slot["starts_at"]: slot for slot in entries}
        current = by_time.get(utc_text(start - SLOT), {}).get("occupancy_pct")
        upcoming = by_time.get(utc_text(start), {}).get("occupancy_pct")
        if venue_id == "college-mess" and current is not None and upcoming is not None:
            if upcoming >= 70 and upcoming - current >= 10:
                alerts.append(alert("mess_increase", venue_id, utc_text(start),
                                    "Mess congestion is expected to increase in the next slot."))
        if venue_id == "brew-bakes" and current is not None:
            quieter = next((
                slot for slot in entries if slot["starts_at"] >= utc_text(start)
                and slot["occupancy_pct"] is not None and slot["occupancy_pct"] <= 45
                and current - slot["occupancy_pct"] >= 15
            ), None)
            if quieter:
                alerts.append(alert("quieter_period", venue_id, quieter["starts_at"],
                                    "Brew Bakes has an upcoming quieter period."))
        if venue_id == "library" and upcoming is not None and upcoming >= 85:
            alerts.append(alert("near_capacity", venue_id, utc_text(start),
                                "Library occupancy is forecast to approach capacity.",
                                identity="library-near-capacity:" + utc_text(start)[:13]))
    if plan is not None:
        earliest, deadline, _ = plan
        events = connection.execute(
            """
            SELECT 1 FROM campus_events
            JOIN venues ON venues.id = campus_events.venue_id
            WHERE venues.slug = ? AND starts_at < ? AND ends_at > ? LIMIT 1
            """,
            (plan_venue, utc_text(deadline), utc_text(earliest)),
        ).fetchall()
        if events:
            grid_start = earliest.replace(minute=earliest.minute // 15 * 15, second=0, microsecond=0)
            grid_end = deadline if deadline.minute % 15 == deadline.second == 0 else next_slot(deadline)
            original = core.forecast(plan_venue, grid_start, grid_end, include_events=False)
            before = core.recommend(plan_venue, original, *plan)["recommendation"]
            current = core.forecast(plan_venue, grid_start, grid_end)
            after = core.recommend(plan_venue, current, *plan)["recommendation"]
            if before and after and before["arrival_at"] != after["arrival_at"]:
                alerts.append(alert("event_changed_arrival", plan_venue, after["arrival_at"],
                                    "A campus event changed the recommended arrival time."))
    return alerts


def alert(kind, venue_id, slot, message, *, identity=None):
    return {
        "id": identity or f"{kind}:{venue_id}:{slot}",
        "kind": kind, "venue_id": venue_id, "starts_at": slot, "message": message,
    }


def sports_alerts(connection, venue, activities, now):
    recent = connection.execute(
        """
        SELECT activity, starts_at, ends_at, party_size, 1 AS units FROM demo_sports_bookings
        WHERE venue_id = ? AND cancelled_at >= ? AND cancelled_at <= ? AND ends_at > ?
        ORDER BY starts_at, activity
        """,
        (venue["id"], utc_text(now - 2 * SLOT), utc_text(now), utc_text(now)),
    ).fetchall()
    alerts = []
    reported = set()
    for row in recent:
        key = row["activity"]
        if key not in activities or key in reported:
            continue
        start = timestamp(row["starts_at"])
        end = start + 2 * SLOT
        rows = active_bookings(connection, venue["id"], start, end)
        capacity = available_places(
            rows, key, activities[key].capacity, venue["capacity"], start, end, units=venue["booking_units"],
        )
        before = available_places(
            rows + list(recent), key, activities[key].capacity, venue["capacity"], start, end,
            units=venue["booking_units"],
        )
        if start > now and capacity and not before:
            notice = alert("demo_booking_available", SPORTS_VENUE, row["starts_at"],
                           f"A demo {activities[key].name} reservation slot has become available.",
                           identity=f"demo_booking_available:{key}:{row['starts_at']}")
            alerts.append({**notice, "activity": key, "simulated": True})
            reported.add(key)
    return alerts
