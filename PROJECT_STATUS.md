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
| `backend-core` | Core dashboard, eight aggregate sources, forecasting, queue estimates, visit recommendations, check-ins, and quiet windows |
| `frontend-ui` | Dashboard, Chart.js forecast, and visit planning interface |
| `integration-advanced` | Recommendation and simulation integration, scenarios, and end-to-end verification |

The core demo uses deterministic synthetic data. Authorized real feeds and pilot validation remain future work. The frontend and advanced branches consume the core through the documented JSON and Python interfaces.
