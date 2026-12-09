# QueueLess

QueueLess forecasts crowding and helps students choose a campus visit time. The Flask app serves the dashboard and versioned API for College Mess, Canteen, Library, Sports Block, and Brew Bakes. It runs locally from SQLite with bundled Chart.js and fonts. It requires no external inference service or AI credentials.

## Run the synthetic campus demo

Use Python 3.10 or newer and run these commands from the repository root.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m flask --app queueless init-db
python -m flask --app queueless run --host 127.0.0.1 --port 5000
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1` before installing the requirements. Open [QueueLess](http://127.0.0.1:5000/) and select **Experience Demo** to replay the synthetic lunch scenario. See [the three-minute demo script](FINAL_DEMO_SCRIPT.md) for a timed walkthrough.

## Verify

```sh
python -m unittest discover -s tests -v
```

With Chromium and Playwright available, run the browser suite against a disposable demo server. Use the same URL for the three feature suites to test the integrated Flask app.

```sh
npm install --no-save --no-package-lock playwright
QUEUELESS_CORE_TEST_URL=http://127.0.0.1:5000 \
QUEUELESS_ADVANCED_TEST_URL=http://127.0.0.1:5000 \
QUEUELESS_SCENARIO_TEST_URL=http://127.0.0.1:5000 \
node tests/frontend.browser.cjs
```

The runner defaults to `/usr/bin/chromium` and accepts `CHROMIUM_EXECUTABLE`. Point `QUEUELESS_TEST_ADMIN_TOKEN` at the disposable server's configured token to exercise source controls and a browser-driven demo reset. The browser tests create reports and reservations. See [test results](TEST_RESULTS.md).

## Deploy with persistent SQLite

The `Procfile` runs Gunicorn with one worker and four threads on Unix-like hosts. Give the application a persistent, writable directory on a single instance and set `QUEUELESS_DATABASE` to an absolute path in that directory. SQLite needs write access to the containing directory for its journals. Run database initialization as a release step with the same configuration used by the server. The development default is `instance/queueless.sqlite3`.

```sh
export QUEUELESS_DATABASE=/var/lib/queueless/queueless.sqlite3
python -m flask --app queueless init-db
gunicorn --workers 1 --threads 4 --bind "0.0.0.0:${PORT:-5000}" 'queueless:create_app()'
```

Use `init-db --no-demo` on a fresh database for authorized data. Initialization is repeatable and preserves existing records. Put the service behind HTTPS and set `QUEUELESS_REPORT_COOKIE_SECURE=true` behind a TLS proxy. Admin writes are disabled by default. For a private operator instance, provide a long random `QUEUELESS_ADMIN_TOKEN` through the process secret store, then enter it when submitting an authorized action in the Admin Dashboard. The browser does not retain the token after submission. **Restart Guide** replays the walkthrough. **Reset demo data** is a separate privileged action that restores the synthetic dataset and clears demo reservations, demo reports and source overrides.

See the [architecture](ARCHITECTURE.md), [algorithms](ALGORITHMS.md), [limitations](LIMITATIONS.md), and [API specification](API_SPEC.md).
