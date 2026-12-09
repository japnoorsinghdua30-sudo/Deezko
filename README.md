# QueueLess

QueueLess is a campus crowd and visit planning project. The Flask and SQLite backend provides forecasts, venue-specific wait estimates, personalized visit plans, quiet windows, and community check-ins. It supports College Mess, Canteen, Library, Sports Block, and Brew Bakes.

## Run locally

Install Python 3.10 or newer. From the repository root on a Unix-like shell, run:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m flask --app queueless init-db
python -m flask --app queueless run
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`. Open [the starter page](http://127.0.0.1:5000/) or query `/api/v1/dashboard` for computed backend data. The starter chart still uses the presentation example. The example chart loads Chart.js 4.5.1 from jsDelivr. Its values are readable as text if that download is unavailable.

The database is created at `instance/queueless.sqlite3`. Re-running `init-db` applies the additive migration and preserves existing data. It seeds the deterministic demo on the first run. Use `init-db --no-demo` on a fresh database to configure authorized measurements. See [the backend handoff](docs/BACKEND_HANDOFF.md) for the example visit request and integration details.

## Repository layout

| Path | Purpose |
| --- | --- |
| `queueless/__init__.py` | Flask application factory |
| `queueless/routes.py` | Page and JSON routes |
| `queueless/db.py`, `queueless/schema.sql` | SQLite lifecycle, schema, and data access |
| `queueless/services/` | Forecasting, source adapters, planning, and demo fixtures |
| `queueless/templates/`, `queueless/static/` | HTML, CSS, and JavaScript |
| `tests/` | Architecture and core backend tests |
| [PROJECT_SPEC.md](PROJECT_SPEC.md), [API_SPEC.md](API_SPEC.md) | Feature design and shared API contracts |
| [PROJECT_STATUS.md](PROJECT_STATUS.md), [AGENTS.md](AGENTS.md) | Branch scope and contributor guide |

## Test

```sh
python -m unittest discover -s tests -v
```
