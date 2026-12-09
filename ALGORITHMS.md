# Algorithms

## Normalize and fuse signals

Eight adapters represent GPS aggregates, community reports, access scans, bookings, people counts, institutional records, order activity, and academic schedules. Direct observations are weighted by source reliability, freshness, coverage, and quality. Correlated access sources share a capped weight budget. At least three distinct reporter identities are required before community occupancy contributes to the public forecast. Independently verified evidence updates a reporter's private reliability as `(2 + sum(accuracy)) / (4 + verified reports)`.

## Forecast occupancy and visits

The 15-minute forecast combines a same-weekday historical baseline with a decaying recent residual. The default recent weight is 30% when both signals are usable. History gets the full weight when recent signals are missing. Academic patterns, bookings, payment activity, and campus events can change demand. The result is clipped to 0–100%. Source switches affect their associated measurement or demand contribution. Operating hours, explicit closures, and reservations remain constraints.

Food-venue wait estimates divide estimated people ahead by service rate and round up. The library estimates seat availability and turnover. Sports waits depend on open reservation inventory. The planner rejects slots that miss the deadline after queueing, activity, preparation, and configured travel. It also checks availability through the end of the visit, then ranks feasible arrivals by wait and arrival time. Quiet windows combine consecutive open slots below the chosen occupancy threshold.

## Simulate scenarios

The simulator loads the actual core baseline and overlays hypothetical demand and operating changes on copies of the slots. It feeds the changes to the same venue-specific queue model, then runs the same planner over the revised series. Any overlapping closure takes precedence. The expected finish includes preparation and waiting. Simulation makes no database writes.

The presentation demo uses synthetic visitor inputs. Eight extra visitors overlap the early-release window at 12:20–12:45 PM. A club event adds 28 people at 1:15 PM and four at 1:30 PM. A Canteen closure diverts 75% of 96 people per slot to the College Mess from 1:00 to 2:00 PM. The synthetic mess model allocates one quarter of the change in crowd headcount to its serving queue. The core computes the resulting wait and arrival.

## Project booking demand and redistribute visits

An active demo booking consumes one reservation unit and its submitted participant places. Default activities project 75% attendance rounded to the nearest person. Booking cancellation releases the capacity and removes expected attendance from the forecast. The booking transaction checks overlapping participant and reservation-unit limits.

The optimizer fixes immovable visits first, then assigns the most constrained flexible visits while checking every slot touched. Its score combines occupancy utilization and arrival pressure, with deterministic tie-breaking. It reports unassigned visits explicitly. General optimization works on 15-minute intervals. The separately labeled 240-visit slide comparison uses 20-minute intervals and illustrates a peak change from 80 to 50.

See [the backend handoff](docs/BACKEND_HANDOFF.md) and [the advanced handoff](docs/ADVANCED_HANDOFF.md) for formulas and complexity.
