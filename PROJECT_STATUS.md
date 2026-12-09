# QueueLess project status

## Shared setup

- Flask app factory, starter page, health route, and venue catalog
- SQLite schema and repeatable initialization for the five campus venues
- Versioned JSON contracts for backend and frontend integration
- Chart.js example populated with illustrative numbers from the presentation
- Architecture smoke tests for Flask, SQLite, and the venue catalog

## Development branches

| Existing branch | Planned scope |
| --- | --- |
| `backend-core` | Historical data, current venue status, forecast and wait calculations, and check-ins |
| `frontend-ui` | Dashboard, Chart.js forecast, and visit planning interface |
| `integration-advanced` | Recommendation and simulation integration, scenarios, and end-to-end verification |

Live occupancy data, venue capacities and service rates, planning algorithms, and simulation behavior remain to be implemented. The shared baseline is proposed in `setup-architecture`.
