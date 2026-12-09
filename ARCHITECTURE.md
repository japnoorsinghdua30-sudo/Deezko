# Architecture

```mermaid
flowchart LR
    Browser["Browser UI and charts"] --> API["Flask /api/v1"]
    API --> Core["Fusion, forecast, and visit planner"]
    API --> Advanced["Bookings, scenarios, redistribution, and insights"]
    Advanced --> Core
    Core --> SQLite["SQLite"]
    Advanced --> SQLite
    Feeds["Authorized aggregate import"] --> SQLite
```

Flask serves the frontend and JSON API from the same origin. The browser uses hash routes, shows timestamps in Asia/Kolkata, and preserves unknown chart values. Charts and fonts are bundled. The server serializes times as UTC and uses 15-minute forecast intervals.

| Modules | Responsibilities |
| --- | --- |
| `routes.py`, `db.py` | Core routes, admin bearer verification, database migrations, aggregate report feed and storage |
| `services/sources.py`, `forecast.py`, `planning.py` | Source normalization and fusion, occupancy and waiting-time forecasts, visit and quiet-window planning |
| `advanced_routes.py`, `services/integrated_scenarios.py` | Advanced API and request-local bridge to core forecast, queue, and planning |
| `services/sports_bookings.py`, `redistribution.py`, `advanced_insights.py` | Reservations and their forecast projection, optimization, aggregate analytics and alerts |
| `static/js` and Flask templates | Dashboard, check-ins, simulation and planner forms, local preferences, and guided demonstration |

Initialization applies the original schema, the core migration, and the additive advanced schema. Reservation creation and cancellation update the core `booking_demand` projection in the same SQLite write transaction. Initialization backfills projections for existing demo reservations. Reset removes only QueueLess demo booking projections and demo reservations from booking data. Imported reservations and other authorized booking rows are preserved.

The public community feed exposes time-binned counts by venue and crowd level. It omits browser identifiers, exact report times, private reliability, and individual optional report values. Reporter and demo booking token hashes stay in SQLite. Administrative write routes require the configured bearer token. The owner-only preview runs with admin writes disabled.
