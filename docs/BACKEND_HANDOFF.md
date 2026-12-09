# QueueLess core backend handoff

The Flask factory and versioned JSON API now serve the five shared venue IDs. The core provides current crowd estimates, 15-minute forecasts, facility-specific wait and finish estimates, visit recommendations, quiet windows, anonymous check-ins, private reporter reliability, and eight aggregate data adapters. The implementation uses Python and SQLite with no external inference. The demo uses the QueueLess DevHaven presentation, especially slide 8, as a deterministic test fixture.

## Run the demo

Install the repository's Python requirements, run `python -m flask --app queueless init-db`, then run `python -m flask --app queueless run`. Reinitializing preserves existing records. Start a fresh database with `init-db --no-demo` for authorized feeds.

The six weekday College Mess lunch fixtures use recorded synthetic queue lengths of 24, 32, 18, 8, 12, and 4 people, with two people served per minute. The planner computes wait and feasibility from those measurements and understands changes to the service rate, the deadline, and the length of the visit.

```http
POST /api/v1/visits/recommend
Content-Type: application/json

{
  "venue_id": "college-mess",
  "earliest_arrival": "2026-12-09T12:30:00+05:30",
  "finish_by": "2026-12-09T14:00:00+05:30",
  "visit_minutes": 20,
  "outbound_travel_minutes": 0,
  "return_travel_minutes": 0
}
```

Selected fields from the result:

```json
{
  "venue_id": "college-mess",
  "reason": null,
  "recommendation": {
    "arrival_at": "2026-12-09T07:45:00Z",
    "departure_at": "2026-12-09T07:45:00Z",
    "expected_occupancy_pct": 48.0,
    "estimated_wait_minutes": 4,
    "activity_minutes": 20,
    "finish_at": "2026-12-09T08:09:00Z",
    "return_at": "2026-12-09T08:09:00Z",
    "waiting_time_saved_minutes": 8,
    "deadline_buffer_minutes": 21,
    "simulated": true
  },
  "rejected_slots": [
    {
      "arrival_at": "2026-12-09T08:15:00Z",
      "expected_finish_at": "2026-12-09T08:37:00Z",
      "expected_return_at": "2026-12-09T08:37:00Z",
      "reason": "deadline_exceeded"
    }
  ]
}
```

In campus time the recommendation arrives at 1:15 PM and finishes at 1:39 PM. The 1:45 PM arrival finishes at 2:07 PM. A 2:07 PM deadline makes that later arrival feasible.

## Endpoints and frontend integration

| Area | Endpoints below `/api/v1` |
| --- | --- |
| Catalog and live dashboard | `GET /venues`, `GET /dashboard`, `GET /venues/{venue_id}/current` |
| Forecast and quiet windows | `GET /venues/{venue_id}/forecast`, `GET /venues/{venue_id}/quiet-windows` |
| Visit planner | `POST /visits/recommend` |
| Reports and private reliability | `POST /venues/{venue_id}/check-ins`, `GET /reporters/me` |
| Source configuration | `GET /sources?venue_id={venue_id}`, `PATCH /sources/{source}` |
| Demo maintenance and verification | `POST /demo/reset`, `POST /check-ins/{report_id}/evaluations` |

Developer 2 can use `GET /api/v1/dashboard` for the location cards, `forecast.slots[].occupancy_pct` for Chart.js, and `recommendation.finish_at` and `return_at` for visit timing. Display UTC timestamps in `Asia/Kolkata`. Preserve chart gaps and distinguish a closed slot from an open slot with missing observations. Use the coverage labels and the simulated flags. The same-origin check-in form can submit `{"crowd_level":"busy","queue_length":14}`. The browser manages the pseudonymous cookie, so reports require no student profile or manually entered reporter ID. The API still accepts the original three crowd levels and their original response shape. The full request fields, definitions and error responses are in the shared specification. [API specification](../API_SPEC.md)

Local administrators may configure a long random `QUEUELESS_ADMIN_TOKEN` and send it as a bearer token. For example, `PATCH /api/v1/sources/camera` with `{"enabled":false}` disables camera estimates. With no configured token, administrative routes return 403. The token belongs in the local environment or server secret store. On HTTPS deployments set `QUEUELESS_REPORT_COOKIE_SECURE=true` if Flask sits behind a TLS proxy.

## Data sources and model

| Source | Adapter and assumptions |
| --- | --- |
| GPS | `aggregate_gps` accepts consented readings in memory for one rectangular geofence. It deduplicates by the latest reading for a short-lived key, drops readings at least ten minutes old, and scores accuracy and boundary uncertainty. A clean aggregate counts distinct participants inside the geofence. The normalization divides by assumed participation and reduces coverage for low participation. Store only the aggregate. |
| Community | Five levels map to 10, 25, 50, 75, and 95% occupancy. The latest report per pseudonym is weighted by recency and private reliability. At least three distinct reports are needed for public community estimates. The same threshold applies separately to optional queue, wait, and seat aggregates. A legacy anonymous stream contributes at most one neutral report. |
| Scanning | With a starting stock from a prior count, add entries and subtract exits. For entry-only intervals, model departures with exponential dwell time and spread new arrivals uniformly over the interval. The default mean visit duration for scan records is 25 minutes and an importer can override it. Entry-only estimates have a quality penalty. |
| Bookings | Active reservations contribute expected attendance in proportion to slot overlap. The interface reads the reserved units, start, end, expected attendance, and cancellation state. For sports visits it checks the peak booked units during the whole activity and looks for available activity slots up to two hours ahead. |
| Camera | Anonymous aggregate people, queue, or free-seat counts supplied with quality and coverage factors. The demo synthesizes counts from the recurring history. |
| College records | Normalized aggregate counts, configured hours, and interval events or closures. To limit correlated access data, scanning and college counts share the maximum weight of the two records. Explicit closures always apply. |
| Payments | Aggregate transaction and order counts plus optional observed throughput. Recent order counts relative to a comparable typical count can shift future demand by up to ten percentage points before weighting. Throughput can update the food queue rate while fresh. The demo uses neutral synthetic transaction activity when no imported feed exists. |
| Academic schedules | Model class starts and ends, common free periods, lunch, labs, exams, and events with configured batch sizes and signed fractions allocated to each venue. Handle one-date overrides through `relevant_date`. Mark routine patterns `baseline_included` to avoid counting regular demand twice. The sum of exceptional adjustments is capped at ±30 pp before source weighting. |

A direct source's effective weight starts at base reliability × freshness × coverage × quality. Freshness is `2^(-age_minutes / half_life)` up to the source expiry reported by the API. Disabled and stale sources contribute zero weight. Correlated access sources share one capped weight budget. The occupancy estimate is the weighted mean over available direct observations. Good coverage requires at least three sufficiently weighted independent sources with low disagreement. Moderate coverage requires a sufficiently weighted independent source and bounded disagreement. Coverage labels describe the inputs and have no measured prediction accuracy attached.

Reporter reliability is `(2 + sum of verified accuracy scores) / (4 + verified reports)`, where an accuracy score is `1 - abs(reported percentage - verified percentage) / 100`. Evaluations reference an independently verified, non-simulated camera or authorized institutional count for the same venue within 15 minutes. Observation quality and coverage each need to be at least 0.5. Evaluation IDs are unique per report. The browser's opaque cookie is stored only as a hash in SQLite. Reports are limited to one per browser pseudonym and venue every five minutes.

The normal forecast is clipped to 0–100 after `0.7 × H + 0.3 × R` and the signed adjustments in percentage points. Set `QUEUELESS_RECENT_WEIGHT` from 0 to 1 to change the recent share. The weekday/slot baseline averages up to eight matching samples from the previous 12 weeks, with synthetic profiles as demo fallback. A dwell-time approximation decomposes the historical net change into departures and newly present arrivals. The projection carries the recent deviation from the anchor baseline, halves the deviation every hour, and stops carrying it after three hours. Recent-only estimates can carry for up to one hour. With no usable recent signal, history gets the full weight. With no usable estimate, occupancy is null. The current endpoint favors fresh fused occupancy and uses the slot forecast as a fallback.

Food venues divide queue length by the current service rate and round up. The planner accounts for preparation separately at Canteen and Brew Bakes. When no dedicated food queue measurement or historical demo queue is usable, the model assigns one quarter of the headcount above 65% occupancy to the queue. The library uses free seats and an assumed seat turnover rate when full. Sports uses remaining reservation units. Zero or missing rates produce unknown waits where a service rate is needed. The planner checks closure overlap through the end of the activity and includes both travel legs when checking the deadline.

## Database and Developer 3 integration

`init-db` applies [the additive migration](../queueless/migrations/001_core.sql) after the original schema. The existing venue IDs and original tables survive initialization. When the default demo is seeded for the first time, it fills null venue capacity and service values. Existing explicit values are retained.

- `venue_profiles` and `operating_hours` configure visit duration, preparation, units and venue hours. Hour ranges are campus minutes from midnight and weekdays are 0 for Monday through 6 for Sunday. Represent an overnight interval using two adjacent calendar-day rows.
- `demo_history` holds recurring synthetic percentages and independent queue measurements. `occupancy_samples` remains the interface for authorized historical headcounts.
- `occupancy_observations` contains allowlisted aggregate metrics. Importers can call `db.record_observation(connection, venue_id, source, observed_at, sample_key, metrics, ...)` in their own transaction. Retrying a venue/source/sample key returns the original observation ID. The ingestion function expects an offset-aware timestamp. Observe the authorization rules before setting `verified=True`.
- `check_in_details` extends the original `check_ins` by ID and preserves all five intensity levels. Legacy readers of the shared table see the original three-level categories. `report_evaluations` adds independent evidence and uses the report ID as its primary key.
- `academic_patterns`, `transaction_activity`, and the original `campus_events` table hold aggregate demand signals. Supply a typical order count for the same comparison window. Keep student lists, payment identifiers, and identifiable media outside QueueLess.
- `booking_demand` is a projection feed for Developer 3. Upsert an opaque `booking_key` with the internal `venues.id`, UTC start and end, expected attendance, units reserved, and cancellation state. Update the projection in the booking transaction when possible. The booking workflow still needs to own reservation creation and enforce capacity atomically. Avoid adding an event adjustment for attendance already carried in the booking feed.
- `source_settings` holds optional source overrides. Demo reset clears these overrides, demo check-ins and their scores, simulated instrument/transaction/academic rows, and restores the deterministic demo seed. Real observations, historical samples, college events, and booking rows survive the reset. Run resets only against the local demo database.

Developer 3 can call `db.load_forecast_inputs(connection, venue_id, start, end, as_of)` and construct `Forecast(venue, inputs, as_of)`. The route wrapper `read_forecast` adds two hours of booking lookahead and includes the current history anchor. Use `Forecast.slots(start, end)` to get the baseline for run-time simulations. `Forecast.is_open(start, end)` and `Forecast.booking_availability(start, end)` expose the planning constraints. `recommend(forecast, earliest, deadline, duration, outbound, return_trip, max_wait)` and `quiet_windows(slots, threshold, as_of)` are independent of Flask and SQLite. Use in-memory inputs for what-if scenarios. The shared contract reserves the simulation route for Developer 3 and currently has no saved-plan endpoint or schema.

## Verification and limitations

`python -m unittest discover -s tests -v` passed 24 tests under Python 3.12 and the existing Flask dependency. The suite covers all five venues, migration of baseline data, missing and stale data, correlated sources, independent evaluation, report privacy and cooldown, event clipping, academic and payment adjustments, venue waits, sports booking constraints, travel, deadline enforcement, quiet-window granularity, and all six presentation slots.

All default demo measurements and venue service assumptions are synthetic. No live institutional feeds, calibrated model, or measured accuracy are available. Coverage is a rule-based quality label. Geofence participation and dwell times require measurements for a pilot. Pseudonymous cooldowns limit repeated reports per browser, and clearing the cookie can bypass that limit. A visit recommendation describes forecast availability and does not reserve resources.
