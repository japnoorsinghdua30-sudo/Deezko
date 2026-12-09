# QueueLess Phase A handoff

## Implemented

- Simulated Sports Block reservations with activity-specific capacity, configurable campus operating hours, a 30-minute booking grid, concurrent capacity checks, bearer-token ownership, and cancellation.
- Isolated 15-minute what-if simulation with injected forecast, queue estimation, and recommendation methods. The presentation fixture runs independently of Flask and SQLite.
- Deterministic 15-minute crowd redistribution with fixed and flexible visits, visit duration, capacity, reservations, arrival pressure, and explicit unassigned demand.
- Read-only analytics for occupancy and historical patterns, peak periods, source freshness, aggregate community reports, demo bookings, projected queue trends when the core adapter is available, and the labeled illustrative comparison.
- In-app rules for upward mess congestion, a quieter Brew Bakes period, a recently reopened demo sports slot, library capacity pressure, and campus event effects on an optional visit plan.

## API and demo configuration

See [API_SPEC.md](../API_SPEC.md) for payloads, availability flags, errors, and response fields. Phase A routes are `GET|POST /api/v1/bookings`, `DELETE /api/v1/bookings/{id}`, `POST /api/v1/simulations`, `POST /api/v1/redistribute`, `GET /api/v1/analytics`, and `GET /api/v1/notifications`.

Run `python -m flask --app queueless init-db` once for a new or existing database. It applies the existing shared schema followed by the additive `advanced_schema.sql`. Phase A adds only the demo booking table and indexes. Existing core tables and data remain compatible. Coordinate future schema changes through the shared migration process.

Supply an optional `DEMO_SPORTS_ACTIVITIES` app config mapping activity IDs to `Activity(name, capacity, expected_attendance_rate=None)`. The optional rate is a share from 0 to 1. Default demo activity capacities are four badminton participants, ten basketball participants, and four table tennis participants. Supply optional `DEMO_SPORTS_HOURS` as a mapping of weekday numbers (Monday = 0) to same-day `(datetime.time, datetime.time)` campus operating hours with 30-minute intervals. Missing weekdays are closed. The defaults are 07:00–21:00 daily. A configured Sports Block venue capacity limits all activities combined. Demo reservations have no connection to the campus booking system.

A first booking returns a random bearer token and stores only its SHA-256 hash. Keep the token private and use it for later bookings and cancellation. There is no token recovery. Analytics omit booking handles and report counts by activity. Configuration is through trusted process settings. The current architecture provides no administrative mutation endpoint or production admin workflow.

## Algorithms and assumptions

**Reservations.** Start-inclusive, end-exclusive intervals permit adjacent reservations. A sweep of start/end events finds peak concurrent places, processing releases before new arrivals at the same timestamp. SQLite `BEGIN IMMEDIATE` serializes the capacity and owner checks with creation or cancellation, so competing reservation requests cannot both claim the last places. For `B` overlapping reservations, a sweep uses `O(B log B)` time and `O(B)` memory. The booking service treats capacity as places for participants.

**What-if scenarios.** The simulator copies the baseline series and applies any overlapping hypothetical events to each slot. It sums signed occupancy changes before clipping, converts visitors into occupancy points using capacity when available, and leaves occupancy unknown when the required inputs are absent. Visitor conversions use the effective capacity. A closure clears occupancy, queue, and wait; a service-rate change requests a fresh queue assessment. For cross-venue effects the specified fraction diverts visitors to another venue and the rest remain at the affected open venue. To compare multiple venues use the same adjustments in separate venue requests. With `S` slots and `E` adjustments, the overlay uses `O(S × E)` time before the core callbacks and `O(S + E)` storage. All writes remain outside the simulator.

Supported event kinds are `early_lecture_release`, `late_lecture_release`, `large_lecture_batch`, `club_event`, `canteen_closure`, `brew_bakes_closure`, `sports_tournament`, `library_exam_demand`, `additional_serving_counters`, and `reduced_service_capacity`. Set the event window and its quantitative inputs explicitly. To represent a shift, combine a negative occupancy adjustment for the original window with demand in the revised window. Service event kinds require an explicit rate or capacity. Closure events default to the named venue. A scenario can include multiple events.

**Redistribution.** Start with background occupancy plus peak concurrent reservations in each slot. Place all fixed visits first. Place flexible visits in order of fewest time candidates, longest slot span, then visit ID. Check every occupied slot against capacity. Among feasible slots, minimize the sum of peak occupancy utilization and projected arriving visits divided by 15-minute service throughput when known. Break ties by the incremental sum of squared occupancy, smallest change from the original arrival, then earliest slot. Report any unassignable visit without reserving space for it. For `V` visits, `S` slots, and max visit span `D`, the greedy planner takes `O(V log V + V × S × D)` worst-case time and `O(V + S + D)` working space, excluding the booking demand lookup. This is a heuristic. A different assignment order can find capacity the heuristic misses. Existing overload and fixed visits remain visible. Peak improvement can include unassigned visits, so read it alongside the unassigned count. Service pressure is a ranking signal. Wait estimates belong to the core adapter. Visit arrivals and occupancy are recorded separately because visits can span multiple slots.

**Notifications.** Polling returns stable IDs that the UI can remember and submit as `seen`. The mess rule requires at least 70% predicted occupancy and a rise of 10 points. The Brew Bakes rule checks the next hour for a drop of at least 15 points to 45% or less. The library rule triggers at 85% forecast occupancy and groups alerts by hour. The sports rule reports at most one available slot per activity after a cancellation within the past 30 minutes, requiring a capacity transition from full to available. The event rule compares core recommendations with and without stored events for the caller's supplied visit plan. Alert thresholds are demonstration defaults.

## Presentation examples

Run:

```sh
PYTHONPATH=. python tests/scenario_demo.py
python -m unittest discover -s tests -v
```

The synthetic adapter uses the baseline occupancy and queue series from the deck's visit illustration (or queues derived from its wait at two people served per minute). It adds synthetic visitors to the queue, recalculates waiting time, ranks feasible arrivals by wait then arrival, and checks the 2:00 PM deadline including the 20-minute meal. The inputs use a 100-person illustrative venue.

| Test case | Synthetic inputs in campus time | Calculated arrival and wait |
| --- | --- | --- |
| Baseline | Available 12:30 PM–2:00 PM, 20-minute meal | 1:15 PM, 4 minutes |
| Early lecture | Six additional visitors in slots intersecting 12:20–12:45 PM | 1:15 PM, 4 minutes |
| Club event | Ten additional visitors at 1:15 PM, two at 1:30 PM | 1:30 PM, 7 minutes |
| Canteen closure | From 1:00–2:00 PM, divert 75% of 24 additional visitors per slot to the mess | 12:30 PM, 12 minutes |

The slide's separate 20-minute comparison has arrivals at 12:00 PM, 12:20 PM, 12:40 PM, 1:00 PM, 1:20 PM, and 1:40 PM. The original `[20, 40, 80, 55, 30, 15]` and optimized `[30, 40, 50, 45, 40, 35]` arrays each sum to 240. Their peaks are 80 and 50. A total of 40 visits change slots and peak falls 37.5%. The comparison uses illustrative data. The general-purpose optimizer calculates its own results on 15-minute slots.

## Pending integration

1. Developer 1 should wrap the actual services in the `CoreAdapter` protocol from `queueless/services/scenarios.py` and set `ADVANCED_CORE_ADAPTER` on the app. Use the existing versioned slots and visit shapes, supply the estimated number of people ahead when known, honor partial-slot closures conservatively, and keep unknown values null. The event comparison requires `forecast(..., include_events=False)`.
2. Developer 1 should call `future_booking_demand(connection, venue_id, start, end, activities)` with the same connection or a fresh read and committed reservations. The adapter takes the numeric SQLite venue ID, a quarter-hour-aligned UTC window, and the configured activity map. It exposes per-slot peak reserved places and per-activity optional expected attendance. Use the projected attendance signal only when a rate is configured and account for any attendance already represented in core demand. The response reflects committed bookings and cancellations immediately. Phase A uses no separate demand table or forecast writes.
3. Developer 2 should connect the agreed versioned routes, display the campus timezone and simulation labels, keep booking tokens private client-side, retain a bounded set of seen alert IDs, and render unavailable forecast fields as gaps or unavailable states.
4. During authorized Phase B, run the full application and real-core demonstrations, verify booking demand against updated forecasts, check browser flows, and review the additive booking schema with both teammates before release. Forecast-dependent API behaviors are verified with injected fixtures. End-to-end tests against the production forecast and frontend remain pending.

## Verification

All 18 tests in the Phase A unittest suite passed. The suite covers the existing architecture, ownership, opening hours, concurrent booking writes, overlapping reservations, capacity across activities, future booking demand, scenario parameters and isolation, presentation outputs, redistribution constraints and demand conservation, API validation, and aggregate insights and deduplication. Phase A uses synthetic fixtures and does not require credentials or external AI services.
