import json
import sqlite3
from datetime import timedelta
from pathlib import Path

import click
from flask import current_app, g
from flask.cli import with_appcontext

from .services.demo import seed_demo
from .services.sources import (
    CROWD_LEVELS, INSTRUMENTS, normalize, normalized_metrics, numeric, report_accuracy,
    reporter_reliability, source_configuration,
)
from .services.sports_bookings import DEFAULT_ACTIVITIES, DEMO_BOOKING_PREFIX, backfill_booking_projections
from .services.timing import parse_time, timestamp


def get_db(*, create=False):
    if "db" not in g:
        path = Path(current_app.config["DATABASE"]).resolve()
        mode = "rwc" if create else "rw"
        connection = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        g.db = connection
    return g.db


def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


@click.command("init-db")
@click.option("--demo/--no-demo", default=True, help="Seed deterministic synthetic data.")
@with_appcontext
def init_db_command(demo):
    """Initialize or migrate the database without clearing existing data."""
    Path(current_app.config["DATABASE"]).resolve().parent.mkdir(
        parents=True, exist_ok=True
    )
    connection = get_db(create=True)
    with current_app.open_resource("schema.sql", mode="r") as schema:
        connection.executescript(schema.read())
    with current_app.open_resource("migrations/001_core.sql", mode="r") as migration:
        connection.executescript(migration.read())
    with current_app.open_resource("advanced_schema.sql", mode="r") as schema:
        connection.executescript("BEGIN;\n" + schema.read() + "\nCOMMIT;")
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        if demo and not demo_enabled(connection):
            seed_demo(connection)
        backfill_booking_projections(
            connection, current_app.config.get("DEMO_SPORTS_ACTIVITIES", DEFAULT_ACTIVITIES),
        )
    click.echo("QueueLess database initialized.")


def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)


def demo_enabled(connection):
    return connection.execute(
        "SELECT 1 FROM core_settings WHERE key = 'demo' AND value = '1'"
    ).fetchone() is not None


def list_venues(connection):
    return connection.execute(
        """
        SELECT slug AS id, name, capacity, service_rate_per_minute
        FROM venues ORDER BY slug
        """
    ).fetchall()


def configured_venues(connection, *, slug=None):
    query = """
        SELECT v.*, p.default_visit_minutes, p.preparation_minutes, p.booking_units
        FROM venues v LEFT JOIN venue_profiles p ON p.venue_id = v.id
    """
    if slug is not None:
        return connection.execute(query + " WHERE v.slug = ?", (slug,)).fetchone()
    return connection.execute(query + " ORDER BY v.slug").fetchall()


def get_sources(connection):
    rows = connection.execute("SELECT * FROM source_settings")
    return source_configuration({row["source"]: row for row in rows})


def set_source(connection, source, *, enabled=None, base_reliability=None):
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        settings = get_sources(connection)[source]
        enabled = settings["enabled"] if enabled is None else enabled
        weight = settings["base_reliability"] if base_reliability is None else base_reliability
        connection.execute(
            """
            INSERT INTO source_settings VALUES (?, ?, ?)
            ON CONFLICT (source) DO UPDATE SET enabled = excluded.enabled,
                base_reliability = excluded.base_reliability
            """,
            (source, int(enabled), weight),
        )
    return {"source": source, "enabled": enabled, "base_reliability": weight}


def get_reports(connection, venue_id, as_of):
    cutoff = timestamp(as_of)
    return connection.execute(
        """
        WITH recent AS (
            SELECT c.id, c.reported_at, COALESCE(d.crowd_level, c.crowd_level) AS crowd_level,
                   d.reporter_hash, d.queue_people, d.wait_minutes, d.seats_available, d.is_demo
            FROM check_ins c LEFT JOIN check_in_details d ON d.check_in_id = c.id
            WHERE c.venue_id = ? AND c.reported_at > ? AND c.reported_at <= ?
        ),
        scores AS (
            SELECT d.reporter_hash, SUM(e.accuracy) AS score_sum, COUNT(*) AS verified_count
            FROM report_evaluations e JOIN check_in_details d ON d.check_in_id = e.check_in_id
            WHERE e.evaluated_at <= ? AND d.reporter_hash IN (SELECT reporter_hash FROM recent)
            GROUP BY d.reporter_hash
        )
        SELECT recent.*, COALESCE(s.score_sum, 0) AS score_sum,
               COALESCE(s.verified_count, 0) AS verified_count
        FROM recent LEFT JOIN scores s USING (reporter_hash)
        ORDER BY reported_at DESC, id DESC
        """,
        (venue_id, timestamp(as_of - timedelta(minutes=45)), cutoff, cutoff),
    ).fetchall()


def community_feed(connection, now, slug):
    bins = connection.execute(
        """
        WITH recent AS (
            SELECT v.slug AS venue_id, COALESCE(d.crowd_level, c.crowd_level) AS crowd_level,
                   substr(c.reported_at, 1, 14) ||
                   printf('%02d:00Z', (CAST(substr(c.reported_at, 15, 2) AS INTEGER) / 15) * 15) AS starts_at
            FROM check_ins c JOIN venues v ON v.id = c.venue_id
            LEFT JOIN check_in_details d ON d.check_in_id = c.id
            WHERE c.reported_at > ? AND c.reported_at <= ? AND (? IS NULL OR v.slug = ?)
        )
        SELECT venue_id, crowd_level, starts_at, count(*) AS report_count
        FROM recent GROUP BY venue_id, crowd_level, starts_at
        ORDER BY starts_at DESC, venue_id, crowd_level LIMIT 30
        """,
        (timestamp(now - timedelta(days=1)), timestamp(now), slug, slug),
    ).fetchall()
    return [dict(row) for row in bins]


def load_forecast_inputs(connection, venue_id, start, end, as_of):
    lower, upper, cutoff = timestamp(start), timestamp(end), timestamp(as_of)
    params = (venue_id, upper, lower)
    demo = demo_enabled(connection)
    observations = []
    for source in sorted(INSTRUMENTS):
        row = connection.execute(
            """
            SELECT * FROM occupancy_observations
            WHERE venue_id = ? AND source = ? AND observed_at <= ? AND (is_simulated = 0 OR ?)
            ORDER BY observed_at DESC, is_simulated ASC, id DESC LIMIT 1
            """,
            (venue_id, source, cutoff, demo),
        ).fetchone()
        if row:
            observations.append(row)
    return {
        "demo": demo,
        "sources": get_sources(connection),
        "hours": connection.execute(
            "SELECT * FROM operating_hours WHERE venue_id = ? ORDER BY weekday, opens_minute",
            (venue_id,),
        ).fetchall(),
        "demo_history": connection.execute(
            "SELECT * FROM demo_history WHERE venue_id = ?", (venue_id,),
        ).fetchall(),
        "history": connection.execute(
            """
            SELECT slot_start, people_count FROM occupancy_samples
            WHERE venue_id = ? AND slot_start >= ? AND slot_start < ?
            ORDER BY slot_start DESC
            """,
            (venue_id, timestamp(as_of - timedelta(weeks=12)), cutoff),
        ).fetchall(),
        "observations": observations,
        "reports": get_reports(connection, venue_id, as_of),
        "events": connection.execute(
            "SELECT * FROM campus_events WHERE venue_id = ? AND starts_at < ? AND ends_at > ? ORDER BY id",
            params,
        ).fetchall(),
        "academic": connection.execute(
            "SELECT * FROM academic_patterns WHERE venue_id = ? ORDER BY id", (venue_id,),
        ).fetchall(),
        "payments": connection.execute(
            """
            SELECT * FROM transaction_activity
            WHERE venue_id = ? AND observed_at <= ? AND (is_simulated = 0 OR ?)
            ORDER BY observed_at DESC LIMIT 1
            """,
            (venue_id, cutoff, demo),
        ).fetchone(),
        "bookings": connection.execute(
            """
            SELECT * FROM booking_demand
            WHERE venue_id = ? AND starts_at < ? AND ends_at > ? AND cancelled = 0
            ORDER BY starts_at, booking_key
            """,
            params,
        ).fetchall(),
    }


def record_observation(
    connection, venue_id, source, observed_at, sample_key, metrics, *,
    coverage=1, quality=1, simulated=False, verified=False,
):
    """Store one aggregate feed sample. Reuse the key to retry delivery."""
    if not isinstance(sample_key, str) or not sample_key or len(sample_key) > 100:
        raise ValueError("Use an aggregate sample key of up to 100 characters.")
    clean = normalized_metrics(source, metrics)
    connection.execute(
        """
        INSERT INTO occupancy_observations
            (venue_id, source, observed_at, sample_key, metrics, coverage, quality,
             is_simulated, is_verified)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (venue_id, source, sample_key) DO NOTHING
        """,
        (venue_id, source, timestamp(observed_at), sample_key, json.dumps(clean),
         numeric(coverage, maximum=1), numeric(quality, maximum=1), int(simulated), int(verified)),
    )
    return connection.execute(
        "SELECT id FROM occupancy_observations WHERE venue_id = ? AND source = ? AND sample_key = ?",
        (venue_id, source, sample_key),
    ).fetchone()["id"]


def add_report(connection, venue_id, reporter, level, now, *, queue, wait, seats):
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        previous = connection.execute(
            """
            SELECT 1 FROM check_ins c JOIN check_in_details d ON c.id = d.check_in_id
            WHERE c.venue_id = ? AND d.reporter_hash = ? AND c.reported_at > ?
            LIMIT 1
            """,
            (venue_id, reporter, timestamp(now - timedelta(minutes=5))),
        ).fetchone()
        if previous:
            return None
        legacy_level = {"very_quiet": "quiet", "extremely_crowded": "busy"}.get(level, level)
        row = connection.execute(
            "INSERT INTO check_ins (venue_id, crowd_level, reported_at) VALUES (?, ?, ?)",
            (venue_id, legacy_level, timestamp(now)),
        )
        connection.execute(
            """
            INSERT INTO check_in_details
                (check_in_id, reporter_hash, crowd_level, queue_people, wait_minutes,
                 seats_available, is_demo)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (row.lastrowid, reporter, level, queue, wait, seats, int(demo_enabled(connection))),
        )
        return row.lastrowid


def get_reporter_score(connection, reporter):
    count, score = connection.execute(
        """
        SELECT COUNT(*), COALESCE(SUM(e.accuracy), 0) FROM report_evaluations e
        JOIN check_in_details d ON d.check_in_id = e.check_in_id WHERE reporter_hash = ?
        """,
        (reporter,),
    ).fetchone()
    return {"reliability": round(reporter_reliability(score, count), 4), "verified_reports": count}


def evaluate_report(connection, report_id, observation_id, now):
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """
            SELECT d.crowd_level, c.reported_at, o.*, v.capacity
            FROM check_ins c JOIN check_in_details d ON c.id = d.check_in_id
            JOIN occupancy_observations o ON c.venue_id = o.venue_id
            JOIN venues v ON v.id = c.venue_id
            WHERE c.id = ? AND o.id = ? AND o.is_verified = 1 AND o.is_simulated = 0
            """,
            (report_id, observation_id),
        ).fetchone()
        if row is None or not row["capacity"]:
            return "invalid_evidence"
        observed = parse_time(row["observed_at"])
        if observed > now or abs(observed - parse_time(row["reported_at"])) > timedelta(minutes=15):
            return "invalid_evidence"
        evidence = normalize(
            row["source"], json.loads(row["metrics"]), row["capacity"], observed,
            coverage=row["coverage"], quality=row["quality"],
        )
        if evidence.coverage < 0.5 or evidence.quality < 0.5:
            return "invalid_evidence"
        accuracy = report_accuracy(CROWD_LEVELS[row["crowd_level"]], evidence.occupancy)
        result = connection.execute(
            """
            INSERT INTO report_evaluations VALUES (?, ?, ?, ?)
            ON CONFLICT (check_in_id) DO NOTHING
            """,
            (report_id, observation_id, accuracy, timestamp(now)),
        )
        return None if result.rowcount else "already_evaluated"


def reset_demo(connection):
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        if not demo_enabled(connection):
            return False
        connection.execute(
            "DELETE FROM check_ins WHERE id IN (SELECT check_in_id FROM check_in_details WHERE is_demo = 1)"
        )
        connection.execute("DELETE FROM source_settings")
        connection.execute("DELETE FROM occupancy_observations WHERE is_simulated = 1")
        connection.execute("DELETE FROM transaction_activity WHERE is_simulated = 1")
        connection.execute("DELETE FROM academic_patterns WHERE is_simulated = 1")
        connection.execute("DELETE FROM demo_history")
        connection.execute("DELETE FROM demo_sports_bookings")
        connection.execute(
            "DELETE FROM booking_demand WHERE is_simulated = 1 AND booking_key GLOB ?",
            (DEMO_BOOKING_PREFIX + "*",),
        )
        seed_demo(connection)
        return True
