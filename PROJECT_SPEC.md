# QueueLess project specification

QueueLess helps students choose a campus venue and arrival time that fits their schedule. It uses historical occupancy counts, voluntary crowd reports, and known campus events to estimate occupancy and queue time.

| Venue | Stable API ID |
| --- | --- |
| College Mess | `college-mess` |
| Canteen | `canteen` |
| Library | `library` |
| Sports Block | `sports-block` |
| Brew Bakes | `brew-bakes` |

The DevHaven QueueLess presentation is a design reference. Its occupancy figures, forecast weights, and waits are illustrative. The database seeds venue names only. Capacity and service rates are nullable until measured or configured.

## Shared architecture

Flask serves semantic HTML, CSS, and JavaScript from the same origin as the versioned JSON API. Chart.js renders occupancy series in the browser. Python services will compute forecasts and recommendations with local data. SQLite stores the venue catalog, historical counts, opt-in reports, and venue-specific event adjustments. QueueLess uses no external LLM APIs.

## Feature design

- **Dashboard.** Show venue status and the age of the latest observation. Distinguish observed counts, community reports, and estimates.
- **Forecast.** Use 15-minute slots in the campus timezone (`Asia/Kolkata`). Estimate occupancy from the weekday/slot history and recent check-ins, with a signed event adjustment in percentage points. The deck's initial formula is `clip(0.7 × H + 0.3 × R + E, 0, 100)`. Fall back to history when recent reports are sparse and report insufficient data when neither signal is usable. Confirm weights and report thresholds with pilot data.
- **Wait estimate.** Divide estimated people ahead by the venue's service rate and round up to a whole minute. An occupancy percentage alone does not give the queue length. Leave wait unknown when the queue estimate or service rate is unavailable.
- **Visit planner.** Evaluate arrivals on the forecast grid within the requested visit window. A candidate is feasible when arrival plus estimated wait plus visit duration fits by the deadline and the venue is open for the visit. Choose the shortest wait, then the earliest arrival. The caller accounts for travel when choosing the window.
- **Check-ins.** Accept anonymous, opt-in quiet, moderate, or busy reports. Store the venue and the server timestamp without student identifiers.
- **What-if simulation.** Apply hypothetical occupancy adjustments or closures to a copy of the baseline and return both series. Keep simulation inputs out of the persistent forecast data.

## Setup scope

This branch establishes a Flask entry point, SQLite initialization, a small starter page, and API contracts. The starter page uses presentation data for its example chart. Live forecasts, recommendations, check-in submissions, and simulations are follow-on features.
