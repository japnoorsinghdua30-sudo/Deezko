CREATE TABLE IF NOT EXISTS demo_sports_bookings (
    id INTEGER PRIMARY KEY,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    activity TEXT NOT NULL,
    owner_hash TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    party_size INTEGER NOT NULL CHECK (party_size > 0),
    created_at TEXT NOT NULL,
    cancelled_at TEXT
);

CREATE INDEX IF NOT EXISTS demo_bookings_window
    ON demo_sports_bookings (venue_id, activity, starts_at, ends_at)
    WHERE cancelled_at IS NULL;

CREATE INDEX IF NOT EXISTS demo_bookings_owner
    ON demo_sports_bookings (owner_hash, starts_at);

CREATE INDEX IF NOT EXISTS demo_bookings_cancelled
    ON demo_sports_bookings (cancelled_at)
    WHERE cancelled_at IS NOT NULL;
