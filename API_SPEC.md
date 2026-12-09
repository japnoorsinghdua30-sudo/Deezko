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
| `POST /api/v1/venues/{venue_id}/check-ins` | `crowd_level` of `very_quiet`, `quiet`, `moderate`, `busy`, or `extremely_crowded`. Optional integers `queue_length`, `estimated_wait_minutes`, `seats_available`. | 201 with integer `id`, `venue_id`, `crowd_level`, and `reported_at`. An HTTP-only pseudonymous cookie is set on the first report. |
| `GET /api/v1/reporters/me` | Browser reporter cookie | 200 with the caller's `reliability` and `verified_reports`. The default is 0.5 with zero verified reports. |
| `POST /api/v1/check-ins/{report_id}/evaluations` | Admin token. JSON with the positive integer `observation_id` of a trusted aggregate observation. | 201 with `report_id` and `status: "evaluated"`. |
| `POST /api/v1/demo/reset` | Admin token. Active demo database. | 200 with `status: "reset"` and `demo: true`. |

A forecast slot contains `starts_at`, `occupancy_pct` (0–100 or null), `estimated_wait_minutes` (nonnegative integer or null), and `is_closed` (boolean). Keep closed slots on the chart timeline with both estimates null. Chart.js uses `starts_at` as the label and `occupancy_pct` as the numeric series, with gaps for null. Open slots include `queue` with venue-specific wait details. The `explanation` includes a breakdown of the historical and recent signals, adjustments, source weights, freshness, coverage, and simulated inputs. Use `explanation.simulated` to label synthetic results when present.

A visit always includes `arrival_at`, `estimated_wait_minutes`, and `finish_at`. It also includes `departure_at` (leave for the venue), `activity_starts_at`, `return_at`, `activity_minutes`, `preparation_minutes`, `total_visit_minutes` (on-site), `total_elapsed_minutes` (with travel), `expected_occupancy_pct`, `deadline_buffer_minutes`, and `waiting_time_saved_minutes` relative to the earliest feasible arrival. With outbound travel, `earliest_arrival` marks the beginning of the student's available time and the planner adds outbound travel before choosing a candidate. `finish_by` includes the return trip. The planner sorts by wait, then arrival time, following the existing visit contract. Use live availability times to plan an upcoming visit. Past windows can be replayed for a demo.

`reason` is null on success. It is `insufficient_data` when no plan exists and an otherwise eligible slot has an unknown wait, or `no_feasible_slot` when available data rules out the candidate slots. Each rejected slot includes `arrival_at`, a machine-readable `reason`, and finish or return estimates when available for a deadline rejection.

Quiet windows contain `starts_at`, `ends_at`, `duration_minutes`, `remaining_minutes`, `minimum_occupancy_pct`, and `maximum_occupancy_pct`. Consecutive slots must be open and strictly below the threshold. Remaining time is reported in 15-minute increments. Closed slots and missing estimates interrupt a window.

Source IDs are `gps`, `community`, `scanning`, `bookings`, `camera`, `college_records`, `payments`, and `academic`. The controls govern estimation and demand contributions. Operating hours, explicit closures, and configured booking inventory remain constraints. Administrative routes require the server-configured `QUEUELESS_ADMIN_TOKEN` sent as `Authorization: Bearer <token>`. Leave the token server-side.

Error responses use the envelope documented above. Use 400 with `invalid_request` for invalid values, 404 with `unknown_venue` or `unknown_source`, 403 for administrator credentials, 409 with `already_evaluated` or `demo_unavailable`, 422 with `invalid_evidence`, 429 with `report_rate_limited`, and 503 with `database_unavailable` when the core database cannot be read.

## Reserved advanced contract

| Method and path | Request | Success response |
| --- | --- | --- |
| `POST /api/v1/simulations` | `venue_id`, `start`, `end`, and `adjustments` array | 200 with `venue_id`, `slot_minutes: 15`, `baseline_slots`, and `simulated_slots`. |

Each simulation adjustment contains `starts_at`, `ends_at`, signed `occupancy_delta_pp` from −100 to 100, and `is_closed`. Intervals are start-inclusive and end-exclusive. Apply overlapping deltas before clipping to 0–100. An overlapping closure takes precedence. Simulations run without database writes.

Use 400 with `invalid_request` for missing fields, invalid values, or inverted time windows. Use 404 with `unknown_venue` for a valid request referencing an absent venue.
