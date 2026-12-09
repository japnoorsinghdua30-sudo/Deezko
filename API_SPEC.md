# QueueLess API specification

The browser calls `/api/v1` on the same origin. Use JSON request and response bodies and `Content-Type: application/json` for POST requests. Venue IDs are stable slugs from `PROJECT_SPEC.md`. New routes should return errors as `{"error":{"code":"unknown_venue","message":"The venue was not found."}}`.

## Implemented

| Method and path | Response |
| --- | --- |
| `GET /api/v1/health` | 200 with `{"status":"ok"}`. Checks that Flask can serve requests. |
| `GET /api/v1/venues` | 200 with a `venues` array sorted by ID. Each entry includes `id`, `name`, `capacity` (positive integer or null), and `service_rate_per_minute` (positive number or null). Returns 503 with `venue_catalog_unavailable` when the catalog cannot be read. |

Example venue entry:

```json
{
  "id": "college-mess",
  "name": "College Mess",
  "capacity": null,
  "service_rate_per_minute": null
}
```

## Planned contracts

These routes are reserved for feature branches. Times are RFC 3339 with an explicit offset (for example, `2026-12-09T13:15:00+05:30`). Emit UTC timestamps in responses and store them in SQLite as fixed-width `YYYY-MM-DDTHH:MM:SSZ` strings so chronological ordering matches text ordering. The frontend displays campus time in `Asia/Kolkata`. Forecast intervals are 15 minutes and ranges are start-inclusive and end-exclusive.

| Method and path | Request | Success response |
| --- | --- | --- |
| `GET /api/v1/venues/{venue_id}/forecast` | Query parameters `start`, `end` on quarter-hour boundaries | 200 with `venue_id`, `slot_minutes: 15`, and ordered `slots` |
| `POST /api/v1/visits/recommend` | `venue_id`, `earliest_arrival`, `finish_by`, positive integer `visit_minutes` | 200 with `venue_id` and `recommendation`, either a visit object or null. Includes `reason` with null, `no_feasible_slot`, or `insufficient_data`. |
| `POST /api/v1/venues/{venue_id}/check-ins` | `crowd_level` of `quiet`, `moderate`, or `busy` | 201 with integer `id`, `venue_id`, `crowd_level`, and `reported_at` |
| `POST /api/v1/simulations` | `venue_id`, `start`, `end`, and `adjustments` array | 200 with `venue_id`, `slot_minutes: 15`, `baseline_slots`, and `simulated_slots` |

A forecast slot contains `starts_at`, `occupancy_pct` (0–100 or null), `estimated_wait_minutes` (nonnegative integer or null), and `is_closed` (boolean). An unavailable estimate is null. Keep closed slots on the chart timeline and return null for both estimates. Chart.js uses `starts_at` as the time label and `occupancy_pct` as the numeric series, with gaps for null estimates.

A visit object contains `arrival_at`, `estimated_wait_minutes`, and `finish_at`. It uses only open slots with known waits, sorting first by wait and then by arrival. Use `insufficient_data` if no recommendation exists and an otherwise eligible slot had an unknown wait. Use `no_feasible_slot` when the available data rules out the candidate slots.

Each simulation adjustment contains `starts_at`, `ends_at`, signed `occupancy_delta_pp` from −100 to 100, and `is_closed`. Intervals are start-inclusive and end-exclusive. Apply overlapping deltas before clipping to 0–100. An overlapping closure takes precedence. Simulations run without database writes.

Use 400 with `invalid_request` for missing fields, invalid values, or inverted time windows. Use 404 with `unknown_venue` for a valid request referencing an absent venue.
