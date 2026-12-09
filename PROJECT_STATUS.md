# QueueLess project status

The integrated Flask application brings together the core forecasting and planning backend, the campus frontend, and advanced booking, simulation, optimization, analytics, and notifications. All five venues share the same versioned API and SQLite database.

| Branch | Scope |
| --- | --- |
| `backend-core` | Core dashboard, eight aggregate source adapters, forecasting, queue estimates, visit recommendations, check-ins, and quiet windows |
| `frontend-ui` | Responsive dashboard, charts, forms, data intelligence, Technical Innovation, and guided demo |
| `integration-advanced` | SQLite demo reservations and demand projection, core-backed scenarios and alerts, redistribution, anonymous feed, authorized source controls and demo reset |

Default forecasts use a deterministic synthetic dataset. Authorized institutional feeds and pilot calibration remain future work. See [verification](TEST_RESULTS.md) and [limits](LIMITATIONS.md).
