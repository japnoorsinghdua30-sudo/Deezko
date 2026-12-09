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

## Phase A advanced endpoints

These endpoints use the same `/api/v1` prefix, timestamps, and error envelope as the shared API. Advanced POST bodies have a 512 KiB limit. Window-based requests accept spans of up to seven days.

| Method and path | Request | Success response |
| --- | --- | --- |
| `GET /api/v1/bookings` | Optional campus `date` in `YYYY-MM-DD`. Optional demo owner bearer token. | 200 with `simulated: true`, `venue_id: "sports-block"`, `reservation_dates`, `operating_hours`, `slot_minutes: 30`, `activities` with available places per slot, and `bookings` for the supplied owner. |
| `POST /api/v1/bookings` | `activity`, `starts_at`, `ends_at`, optional `party_size` (default 1) and `venue_id` (default `sports-block`). Optional demo owner bearer token. | 201 with `simulated: true`, `venue_id`, and `booking`. The first successful POST without a bearer token also returns `owner_token`. |
| `DELETE /api/v1/bookings/{id}` | Demo owner bearer token. | 200 with `simulated: true`, `venue_id`, and the cancelled `booking`. A repeat by the owner returns the same cancellation timestamp. |
| `POST /api/v1/simulations` | Reserved contract above, with optional visit details and event parameters below. | 200 with the baseline and simulated series, `explanation`, and visit outcomes when requested. |
| `POST /api/v1/redistribute` | `venue_id`, `start`, `end`, `visits`, optional `background_occupancy`, optional `capacity` and `service_rate_per_minute`. | 200 with `simulated: true`, `venue_id`, slot timestamps, original and optimized arrivals and occupancy, reserved places, peaks, moved and unassigned demand, assignments, reduction percentage, and an explanation. |
| `GET /api/v1/analytics` | Optional `start` and `end` together. Default is the preceding seven days. | 200 with per-venue samples, weekday/time patterns, peaks, estimated queue trends when available, source health, report counts, capacities and rates, aggregate demo bookings, and the labeled presentation comparison. |
| `GET /api/v1/notifications` | Optional repeated `seen` notification IDs. To include a visit-change alert, pass all of `venue_id`, `earliest_arrival`, `finish_by`, and `visit_minutes`. | 200 with `notifications` and `forecast_alerts_available`. Each alert has a stable `id`, `kind`, `venue_id`, `starts_at`, and `message`. Booking alerts include `simulated: true` and `activity`. |

Booking objects include `id`, `activity`, `starts_at`, `ends_at`, `party_size`, and nullable `cancelled_at`. Keep the opaque `owner_token` and send `Authorization: Bearer <owner_token>` on subsequent owner requests. A missing token on DELETE gives `401 booking_owner_required`. An unknown booking or wrong owner gives `404 booking_not_found`. Insufficient capacity, an overlapping booking by the same owner, or cancellation after a booking starts gives `409 booking_conflict`. The booking horizon is 14 campus dates including today. Venue and activity limits apply across every portion of the reservation.

Simulation adjustments accept optional `kind`, `affected_venue_id` (defaults to the requested venue or the named venue for closure kinds), nonnegative `additional_visitors` per touched forecast slot, `severity` in 0–1, positive `service_rate_per_minute` and `capacity`, and `redistribute_to` with optional `redistribution_fraction` in 0–1 (default 1). Each affected slot is treated as a whole when it intersects an event. Service rate and capacity override the venue values, with the last applicable override for each field taking precedence. Severity scales the visitor count and occupancy delta. Event kinds and synthetic parameters are listed in [the advanced handoff](docs/ADVANCED_HANDOFF.md). Series entries add nullable `estimated_queue_people`. For `visit: {earliest_arrival, finish_by, visit_minutes}` within the simulation window, the response adds `baseline_recommendation`, `simulated_recommendation`, corresponding `*_reason` fields, and nullable `expected_completion_at`. The route returns `503 core_unavailable` until the forecast adapter is connected.

For redistribution, each visit has an opaque demo `id`, a quarter-hour `original_arrival`, and positive integer `visit_minutes`. Provide both `earliest_arrival` and `finish_by` for a flexible visit. Omit both for a fixed visit. `background_occupancy` is one nonnegative count per slot and excludes submitted visits and demo reservations. The default is zero. When the venue has no capacity configured, supply a synthetic capacity. A request can lower a configured capacity. Each `assignments` value is a UTC time or null. `original_distribution` and `optimized_distribution` count scheduled arrivals. `original_peak`, `optimized_peak`, and `peak_reduction_pct` use concurrent occupancy including background and reservations. Check `unassigned_demand` alongside peak reduction.

Clients should deduplicate notifications by ID and can send up to 100 received IDs as `seen` to suppress repeats. Queue trend and forecast alert availability are exposed separately during core integration. Analytics and notifications are read-only.
