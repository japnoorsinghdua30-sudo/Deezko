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

## Core backend

Times use RFC 3339 with seconds and an explicit offset, for example `2026-12-09T13:15:00+05:30`. Responses and SQLite use UTC as `YYYY-MM-DDTHH:MM:SSZ`. Display campus time in `Asia/Kolkata`. Forecast and quiet-window ranges use 15-minute boundaries, start-inclusive and end-exclusive. Forecast and planner requests are limited to seven days per request.

| Method and path | Request | Success response |
| --- | --- | --- |
| `GET /api/v1/dashboard` | Optional `threshold_pct` (default 50) | 200 with `as_of`, `slot_minutes`, `demo`, `threshold_pct` and a sorted `venues` array. Entries contain the catalog fields, `current`, default visit duration and finish estimates, and quiet windows for the next eight hours. |
| `GET /api/v1/venues/{venue_id}/current` | Venue in path | 200 with `venue_id`, `as_of`, and the current forecast slot fields. Fresh direct occupancy takes precedence. |
| `GET /api/v1/venues/{venue_id}/forecast` | Query `start`, `end` | 200 with `venue_id`, `slot_minutes: 15`, and ordered `slots`. |
| `GET /api/v1/venues/{venue_id}/quiet-windows` | Query `start`, `end`, optional `threshold_pct` (0–100, default 50) | 200 with `venue_id`, `slot_minutes`, `threshold_pct`, and `windows`. |
| `GET /api/v1/sources` | Optional `venue_id` query | 200 with eight `sources`. A venue query includes availability, timing and freshness details where applicable. |
| `PATCH /api/v1/sources/{source}` | Admin token. JSON with either or both of `enabled` (boolean) and `base_reliability` (0–1) | 200 with the updated source configuration. |
| `POST /api/v1/visits/recommend` | `venue_id`, `earliest_arrival`, `finish_by`, positive integer `visit_minutes`; optional `outbound_travel_minutes`, `return_travel_minutes` (default 0) and `max_wait_minutes` | 200 with `venue_id`, `recommendation`, `reason`, `explanation`, ranked `alternatives`, and `rejected_slots`. |
| `GET /api/v1/check-ins` | Optional `venue_id`. | 200 with up to 30 `reports` grouped by 15-minute `starts_at`, `venue_id`, and `crowd_level` over the past 24 hours. Each group contains `report_count`. |
| `POST /api/v1/venues/{venue_id}/check-ins` | `crowd_level` of `very_quiet`, `quiet`, `moderate`, `busy`, or `extremely_crowded`. Optional integers `queue_length`, `estimated_wait_minutes`, `seats_available`. | 201 with integer `id`, `venue_id`, `crowd_level`, and `reported_at`. An HTTP-only pseudonymous cookie is set on the first report. |
| `GET /api/v1/reporters/me` | Browser reporter cookie | 200 with the caller's `reliability` and `verified_reports`. The default is 0.5 with zero verified reports. |
| `POST /api/v1/check-ins/{report_id}/evaluations` | Admin token. JSON with the positive integer `observation_id` of a trusted aggregate observation. | 201 with `report_id` and `status: "evaluated"`. |
| `POST /api/v1/demo/reset` | Admin token. Active demo database. | 200 with `status: "reset"` and `demo: true`. |

A forecast slot contains `starts_at`, `occupancy_pct` (0–100 or null), `estimated_wait_minutes` (nonnegative integer or null), and `is_closed` (boolean). Keep closed slots on the chart timeline with both estimates null. Chart.js uses `starts_at` as the label and `occupancy_pct` as the numeric series, with gaps for null. Open slots include `queue` with venue-specific wait details. The `explanation` includes a breakdown of the historical and recent signals, adjustments, source weights, freshness, coverage, and simulated inputs. Use `explanation.simulated` to label synthetic results when present.

A visit always includes `arrival_at`, `estimated_wait_minutes`, and `finish_at`. It also includes `departure_at` (leave for the venue), `activity_starts_at`, `return_at`, `activity_minutes`, `preparation_minutes`, `total_visit_minutes` (on-site), `total_elapsed_minutes` (with travel), `expected_occupancy_pct`, `deadline_buffer_minutes`, and `waiting_time_saved_minutes` relative to the earliest feasible arrival. With outbound travel, `earliest_arrival` marks the beginning of the student's available time and the planner adds outbound travel before choosing a candidate. `finish_by` includes the return trip. The planner sorts by wait, then arrival time, following the existing visit contract. Use live availability times to plan an upcoming visit. Past windows can be replayed for a demo.

`reason` is null on success. It is `insufficient_data` when no plan exists and an otherwise eligible slot has an unknown wait, or `no_feasible_slot` when available data rules out the candidate slots. Each rejected slot includes `arrival_at`, a machine-readable `reason`, and finish or return estimates when available for a deadline rejection.

Quiet windows contain `starts_at`, `ends_at`, `duration_minutes`, `remaining_minutes`, `minimum_occupancy_pct`, and `maximum_occupancy_pct`. Consecutive slots must be open and strictly below the threshold. Remaining time is reported in 15-minute increments. Closed slots and missing estimates interrupt a window.

Source IDs are `gps`, `community`, `scanning`, `bookings`, `camera`, `college_records`, `payments`, and `academic`. The controls govern estimation and demand contributions. Operating hours, explicit closures, and configured booking inventory remain constraints. Administrative routes require the server-configured `QUEUELESS_ADMIN_TOKEN` sent as `Authorization: Bearer <token>`. Configure the token on the server and enter it only for authorized actions. Clients must avoid persisting it.

Error responses use the envelope documented above. Use 400 with `invalid_request` for invalid values, 404 with `unknown_venue` or `unknown_source`, 403 for administrator credentials, 409 with `already_evaluated` or `demo_unavailable`, 422 with `invalid_evidence`, 429 with `report_rate_limited`, and 503 with `database_unavailable` when the core database cannot be read.

## Simulation base contract

| Method and path | Request | Success response |
| --- | --- | --- |
| `POST /api/v1/simulations` | `venue_id`, `start`, `end`, and `adjustments` array | 200 with `venue_id`, `slot_minutes: 15`, `baseline_slots`, and `simulated_slots`. |

Each simulation adjustment contains `starts_at`, `ends_at`, signed `occupancy_delta_pp` from −100 to 100, and `is_closed`. Intervals are start-inclusive and end-exclusive. Apply overlapping deltas before clipping to 0–100. An overlapping closure takes precedence. Simulations run without database writes.

Use 400 with `invalid_request` for missing fields, invalid values, or inverted time windows. Use 404 with `unknown_venue` for a valid request referencing an absent venue.

## Advanced endpoints

These endpoints use the same `/api/v1` prefix, timestamps, and error envelope as the shared API. Advanced POST bodies have a 512 KiB limit. Window-based requests accept spans of up to seven days.

| Method and path | Request | Success response |
| --- | --- | --- |
| `GET /api/v1/bookings` | Optional campus `date` in `YYYY-MM-DD`. Optional demo owner bearer token. | 200 with `simulated: true`, `venue_id: "sports-block"`, `reservation_dates`, `operating_hours`, `slot_minutes: 30`, `activities` with available places per slot, and `bookings` for the supplied owner. |
| `POST /api/v1/bookings` | `activity`, `starts_at`, `ends_at`, optional `party_size` (default 1) and `venue_id` (default `sports-block`). Optional demo owner bearer token. | 201 with `simulated: true`, `venue_id`, and `booking`. The first successful POST without a bearer token also returns `owner_token`. |
| `DELETE /api/v1/bookings/{id}` | Demo owner bearer token. | 200 with `simulated: true`, `venue_id`, and the cancelled `booking`. A repeat by the owner returns the same cancellation timestamp. |
| `POST /api/v1/simulations` | Base contract above, with optional visit details and event parameters below. | 200 with the baseline and simulated series, `explanation`, and visit outcomes when requested. |
| `POST /api/v1/redistribute` | `venue_id`, `start`, `end`, `visits`, optional `background_occupancy`, optional `capacity` and `service_rate_per_minute`. | 200 with `simulated: true`, `venue_id`, slot timestamps, original and optimized arrivals and occupancy, reserved places, peaks, moved and unassigned demand, assignments, reduction percentage, and an explanation. |
| `GET /api/v1/analytics` | Optional `start` and `end` together. Default is the preceding seven days. | 200 with per-venue samples, weekday/time patterns, peaks, estimated queue trends when available, source health, report counts, capacities and rates, aggregate demo bookings, and the labeled presentation comparison. |
| `GET /api/v1/notifications` | Optional repeated `seen` notification IDs. To include a visit-change alert, pass all of `venue_id`, `earliest_arrival`, `finish_by`, and `visit_minutes`. | 200 with `notifications` and `forecast_alerts_available`. Each alert has a stable `id`, `kind`, `venue_id`, `starts_at`, and `message`. Booking alerts include `simulated: true` and `activity`. |

Booking objects include `id`, `activity`, `starts_at`, `ends_at`, `party_size`, and nullable `cancelled_at`. Keep the opaque `owner_token` and send `Authorization: Bearer <owner_token>` on subsequent owner requests. A missing token on DELETE gives `401 booking_owner_required`. An unknown booking or wrong owner gives `404 booking_not_found`. Insufficient capacity, an overlapping booking by the same owner, or cancellation after a booking starts gives `409 booking_conflict`. The booking horizon is 14 campus dates including today. Venue, activity, and reservation-unit limits apply across the reservation. Demo booking endpoints return `409 demo_unavailable` on a database initialized without demo data. Creation and cancellation update the core demand projection atomically.

Simulation adjustments accept optional `kind`, `affected_venue_id` (defaults to the requested venue or the named venue for closure kinds), nonnegative `additional_visitors` per touched forecast slot, `severity` in 0–1, positive `service_rate_per_minute` and `capacity`, and `redistribute_to` with optional `redistribution_fraction` in 0–1 (default 1). Each affected slot is treated as a whole when it intersects an event. Service rate and capacity override the venue values, with the last applicable override for each field taking precedence. Severity scales the visitor count and occupancy delta. Event kinds and synthetic parameters are listed in [the advanced handoff](docs/ADVANCED_HANDOFF.md) and [the integrated algorithm notes](ALGORITHMS.md). Series entries add nullable `estimated_queue_people`. For `visit: {earliest_arrival, finish_by, visit_minutes}` within the simulation window, the response adds `baseline_recommendation`, `simulated_recommendation`, corresponding `*_reason` fields, and nullable `expected_completion_at`. The integrated app uses the core forecasting and planning services for both series.

For redistribution, each visit has an opaque demo `id`, a quarter-hour `original_arrival`, and positive integer `visit_minutes`. Provide both `earliest_arrival` and `finish_by` for a flexible visit. Omit both for a fixed visit. `background_occupancy` is one nonnegative count per slot and excludes submitted visits and demo reservations. The default is zero. When the venue has no capacity configured, supply a synthetic capacity. A request can lower a configured capacity. Each `assignments` value is a UTC time or null. `original_distribution` and `optimized_distribution` count scheduled arrivals. `original_peak`, `optimized_peak`, and `peak_reduction_pct` use concurrent occupancy including background and reservations. Check `unassigned_demand` alongside peak reduction.

Clients should deduplicate notifications by ID and can send up to 100 received IDs as `seen` to suppress repeats. Queue trend and forecast alert availability are exposed separately. A successful authorized demo reset clears demo reports and scores, synthetic feed overrides, source overrides, demo reservations and their forecast projections, and restores the synthetic seed. Analytics and notifications are read-only.
