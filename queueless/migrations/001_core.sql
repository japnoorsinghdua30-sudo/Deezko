BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS venue_profiles (
    venue_id INTEGER PRIMARY KEY REFERENCES venues(id),
    default_visit_minutes INTEGER NOT NULL CHECK (default_visit_minutes > 0),
    preparation_minutes INTEGER NOT NULL CHECK (preparation_minutes >= 0),
    booking_units INTEGER NOT NULL DEFAULT 0 CHECK (booking_units >= 0)
);

CREATE TABLE IF NOT EXISTS operating_hours (
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    opens_minute INTEGER NOT NULL CHECK (opens_minute BETWEEN 0 AND 1439),
    closes_minute INTEGER NOT NULL CHECK (closes_minute BETWEEN 1 AND 1440 AND closes_minute > opens_minute),
    PRIMARY KEY (venue_id, weekday, opens_minute)
);

CREATE TABLE IF NOT EXISTS demo_history (
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    slot_minute INTEGER NOT NULL CHECK (slot_minute BETWEEN 0 AND 1425 AND slot_minute % 15 = 0),
    occupancy_pct REAL NOT NULL CHECK (occupancy_pct BETWEEN 0 AND 100),
    queue_people REAL CHECK (queue_people >= 0),
    PRIMARY KEY (venue_id, weekday, slot_minute)
);

CREATE TABLE IF NOT EXISTS occupancy_observations (
    id INTEGER PRIMARY KEY,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    source TEXT NOT NULL CHECK (source IN ('gps', 'scanning', 'camera', 'college_records')),
    observed_at TEXT NOT NULL,
    sample_key TEXT NOT NULL,
    metrics TEXT NOT NULL,
    coverage REAL NOT NULL CHECK (coverage BETWEEN 0 AND 1),
    quality REAL NOT NULL CHECK (quality BETWEEN 0 AND 1),
    is_simulated INTEGER NOT NULL CHECK (is_simulated IN (0, 1)),
    is_verified INTEGER NOT NULL DEFAULT 0 CHECK (
        is_verified IN (0, 1) AND (is_verified = 0 OR (is_simulated = 0 AND source IN ('camera', 'college_records')))
    ),
    UNIQUE (venue_id, source, sample_key)
);
CREATE INDEX IF NOT EXISTS observations_venue_time
    ON occupancy_observations (venue_id, source, observed_at DESC);

CREATE TABLE IF NOT EXISTS check_in_details (
    check_in_id INTEGER PRIMARY KEY REFERENCES check_ins(id) ON DELETE CASCADE,
    reporter_hash TEXT NOT NULL,
    crowd_level TEXT NOT NULL CHECK (crowd_level IN ('very_quiet', 'quiet', 'moderate', 'busy', 'extremely_crowded')),
    queue_people INTEGER CHECK (queue_people >= 0),
    wait_minutes INTEGER CHECK (wait_minutes >= 0),
    seats_available INTEGER CHECK (seats_available >= 0),
    is_demo INTEGER NOT NULL CHECK (is_demo IN (0, 1))
);
CREATE INDEX IF NOT EXISTS check_in_reporter ON check_in_details (reporter_hash, check_in_id);

CREATE TABLE IF NOT EXISTS report_evaluations (
    check_in_id INTEGER PRIMARY KEY REFERENCES check_in_details(check_in_id) ON DELETE CASCADE,
    observation_id INTEGER NOT NULL REFERENCES occupancy_observations(id),
    accuracy REAL NOT NULL CHECK (accuracy BETWEEN 0 AND 1),
    evaluated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_settings (
    source TEXT PRIMARY KEY CHECK (source IN (
        'gps', 'community', 'scanning', 'bookings', 'camera', 'college_records', 'payments', 'academic'
    )),
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    base_reliability REAL NOT NULL CHECK (base_reliability BETWEEN 0 AND 1)
);

CREATE TABLE IF NOT EXISTS academic_patterns (
    id INTEGER PRIMARY KEY,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    kind TEXT NOT NULL CHECK (kind IN ('class_start', 'class_end', 'free_period', 'lunch', 'lab', 'exam', 'event')),
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    opens_minute INTEGER NOT NULL CHECK (opens_minute BETWEEN 0 AND 1439),
    closes_minute INTEGER NOT NULL CHECK (closes_minute BETWEEN 1 AND 1440 AND closes_minute > opens_minute),
    relevant_date TEXT,
    batch_size INTEGER NOT NULL CHECK (batch_size >= 0),
    allocation REAL NOT NULL CHECK (allocation BETWEEN -1 AND 1),
    baseline_included INTEGER NOT NULL CHECK (baseline_included IN (0, 1)),
    is_simulated INTEGER NOT NULL DEFAULT 0 CHECK (is_simulated IN (0, 1))
);
CREATE INDEX IF NOT EXISTS academic_venue_weekday ON academic_patterns (venue_id, weekday);

CREATE TABLE IF NOT EXISTS transaction_activity (
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    observed_at TEXT NOT NULL,
    order_count INTEGER NOT NULL CHECK (order_count >= 0),
    transaction_count INTEGER CHECK (transaction_count >= 0),
    typical_order_count REAL NOT NULL CHECK (typical_order_count > 0),
    throughput_per_minute REAL CHECK (throughput_per_minute >= 0),
    is_simulated INTEGER NOT NULL DEFAULT 0 CHECK (is_simulated IN (0, 1)),
    PRIMARY KEY (venue_id, observed_at)
);

CREATE TABLE IF NOT EXISTS booking_demand (
    booking_key TEXT PRIMARY KEY,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    expected_attendance INTEGER NOT NULL CHECK (expected_attendance >= 0),
    units_reserved INTEGER NOT NULL CHECK (units_reserved > 0),
    cancelled INTEGER NOT NULL DEFAULT 0 CHECK (cancelled IN (0, 1)),
    is_simulated INTEGER NOT NULL DEFAULT 0 CHECK (is_simulated IN (0, 1))
);
CREATE INDEX IF NOT EXISTS bookings_venue_time ON booking_demand (venue_id, starts_at);

CREATE TABLE IF NOT EXISTS core_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

COMMIT;
