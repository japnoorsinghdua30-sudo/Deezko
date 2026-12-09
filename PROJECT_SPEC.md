# QueueLess project specification

QueueLess helps students choose a campus venue and arrival time that fits their schedule. It uses historical occupancy counts, voluntary crowd reports, and known campus events to estimate occupancy and queue time.

| Venue | Stable API ID |
| --- | --- |
| College Mess | `college-mess` |
| Canteen | `canteen` |
| Library | `library` |
| Sports Block | `sports-block` |
| Brew Bakes | `brew-bakes` |

The DevHaven QueueLess presentation is a design reference. Its occupancy figures, forecast weights, and waits are illustrative. The default demo seeds synthetic venue capacities, service rates, operating hours, and historical profiles. Optional initialization without the demo leaves unconfigured catalog values nullable.

## Shared architecture

Flask serves semantic HTML, CSS, and JavaScript from the same origin as the versioned JSON API. Chart.js renders occupancy series in the browser. Python services compute forecasts and recommendations with local data. SQLite stores the venue catalog, historical counts, opt-in reports, and venue-specific event adjustments. QueueLess uses no external LLM APIs.

## Feature design

- **Dashboard.** Show venue status and the age of the latest observation. Distinguish observed counts, community reports, and estimates.
- **Forecast.** Use 15-minute slots in the campus timezone (`Asia/Kolkata`). Estimate occupancy from the weekday/slot history and recent check-ins, with signed academic, booking, transaction, and event adjustments in percentage points. The deck's initial formula is `clip(0.7 × H + 0.3 × R + E, 0, 100)`. Fall back to history when recent reports are sparse and report insufficient data when neither signal is usable. Confirm weights and report thresholds with pilot data.
- **Wait estimate.** Divide estimated people ahead by the venue's service rate and round up to a whole minute. An occupancy percentage alone does not give the queue length. Leave wait unknown when a required queue estimate or service rate is unavailable. Library estimates use seat availability and turnover, and sports estimates use booking inventory.
- **Visit planner.** Evaluate arrivals on the forecast grid within the requested visit window. A candidate is feasible when arrival plus estimated wait plus visit duration fits by the deadline alongside optional outbound travel, preparation, and return travel. Require operating hours and booking capacity where applicable. Choose the shortest wait, then the earliest arrival.
- **Check-ins.** Accept five opt-in crowd levels and optional queue or seat observations. Use a pseudonymous browser cookie for rate limiting and private, evidence-based reliability.
- **What-if simulation.** Apply hypothetical occupancy adjustments or closures to a copy of the baseline and return both series. Keep simulation inputs out of the persistent forecast data.

## Integration scope

The Flask dashboard uses the versioned JSON endpoints for forecasts, visits, check-ins, demo sports bookings, what-if simulations, optimization, analytics, and notifications. Source settings and demo reset are authorized operations. The guided demo uses deterministic synthetic inputs and the actual core algorithms. See [the architecture](ARCHITECTURE.md) for data flow and [limitations](LIMITATIONS.md) for deployment and source assumptions.
