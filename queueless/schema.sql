BEGIN;

CREATE TABLE IF NOT EXISTS venues (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER CHECK (capacity > 0),
    service_rate_per_minute REAL CHECK (service_rate_per_minute > 0)
);

CREATE TABLE IF NOT EXISTS occupancy_samples (
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    slot_start TEXT NOT NULL,
    people_count INTEGER NOT NULL CHECK (people_count >= 0),
    PRIMARY KEY (venue_id, slot_start)
);

CREATE TABLE IF NOT EXISTS check_ins (
    id INTEGER PRIMARY KEY,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    crowd_level TEXT NOT NULL CHECK (crowd_level IN ('quiet', 'moderate', 'busy')),
    reported_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS check_ins_venue_time
    ON check_ins (venue_id, reported_at);

CREATE TABLE IF NOT EXISTS campus_events (
    id INTEGER PRIMARY KEY,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    label TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    occupancy_delta_pp REAL NOT NULL CHECK (occupancy_delta_pp BETWEEN -100 AND 100),
    is_closed INTEGER NOT NULL DEFAULT 0 CHECK (is_closed IN (0, 1))
);
CREATE INDEX IF NOT EXISTS campus_events_venue_time
    ON campus_events (venue_id, starts_at);

INSERT INTO venues (slug, name) VALUES
    ('college-mess', 'College Mess'),
    ('canteen', 'Canteen'),
    ('library', 'Library'),
    ('sports-block', 'Sports Block'),
    ('brew-bakes', 'Brew Bakes')
ON CONFLICT (slug) DO NOTHING;

COMMIT;
