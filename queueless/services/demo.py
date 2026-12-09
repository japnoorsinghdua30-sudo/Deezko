"""Deterministic demo fixtures. The lunch scenario comes from presentation slide 8."""

PROFILES = {
    "college-mess": (200, 2, 20, 0, 0, [(450, 600), (720, 900), (1140, 1320)]),
    "canteen": (80, 2, 15, 5, 0, [(540, 1320)]),
    "library": (240, 1, 45, 0, 0, [(480, 1380)]),
    "sports-block": (100, 2, 45, 0, 4, [(420, 1320)]),
    "brew-bakes": (48, 1.5, 15, 7, 0, [(540, 1260)]),
}

# Campus minute, percentage of capacity, and measured people ahead.
MESS_LUNCH = {
    750: (82, 24),
    765: (88, 32),
    780: (70, 18),
    795: (48, 8),
    810: (56, 12),
    825: (40, 4),
}


def demo_history(slug, weekday, minute):
    if slug == "college-mess" and weekday < 5 and minute in MESS_LUNCH:
        return MESS_LUNCH[minute]
    level = 24 + max(0, 44 - abs(minute - 780) // 5)
    if slug in {"library", "sports-block"}:
        level = 25 + max(0, 45 - abs(minute - 1020) // 6)
    if weekday >= 5:
        level -= 12
    queue = max(0, (level - 35) // 3)
    return level, queue


def seed_demo(connection):
    rows = connection.execute("SELECT id, slug FROM venues").fetchall()
    for row in rows:
        venue_id, slug = row["id"], row["slug"]
        if slug not in PROFILES:
            continue
        capacity, rate, visit, prep, units, hours = PROFILES[slug]
        connection.execute(
            """
            UPDATE venues SET capacity = COALESCE(capacity, ?),
            service_rate_per_minute = COALESCE(service_rate_per_minute, ?)
            WHERE id = ?
            """,
            (capacity, rate, venue_id),
        )
        connection.execute(
            "INSERT INTO venue_profiles VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
            (venue_id, visit, prep, units),
        )
        connection.executemany(
            "INSERT INTO operating_hours VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
            ((venue_id, day, opens, closes) for day in range(7) for opens, closes in hours),
        )
        connection.executemany(
            "INSERT INTO demo_history VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
            (
                (venue_id, day, minute, *demo_history(slug, day, minute))
                for day in range(7)
                for opens, closes in hours
                for minute in range(opens, closes, 15)
            ),
        )
        allocation = {"college-mess": 0.4, "canteen": 0.25, "brew-bakes": 0.15,
                      "library": 0.1, "sports-block": 0.1}[slug]
        connection.executemany(
            """
            INSERT INTO academic_patterns
                (venue_id, kind, weekday, opens_minute, closes_minute, batch_size,
                 allocation, baseline_included, is_simulated)
            VALUES (?, 'lunch', ?, 750, 840, 120, ?, 1, 1)
            """,
            ((venue_id, day, allocation) for day in range(5)),
        )
    connection.execute("INSERT INTO core_settings VALUES ('demo', '1') ON CONFLICT DO NOTHING")
