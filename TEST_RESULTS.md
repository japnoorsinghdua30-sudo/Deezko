# Test results

Verified the assembled QueueLess application on December 9, 2026.

## Automated backend checks

`python -m unittest discover -s tests -v` passed all **44 tests** across architecture, core, advanced, and integration suites. The integration tests use SQLite and the real forecasting and planning services. Isolated advanced unit tests retain their injected fixtures.

The tests cover source toggles and missing-input historical fallback, check-in persistence and independent reliability evaluation, the anonymous report feed, admin authorization, demo migration and reset, transactional booking conflicts and forecast effects, simulation isolation, and optimizer feasibility and demand conservation.

| Actual core scenario | Calculated IST arrival | Wait |
| --- | --- | --- |
| Baseline | 1:15 PM | 4 minutes |
| Early lecture release | 1:15 PM | 4 minutes |
| Club event | 1:30 PM | 7 minutes |
| Canteen closure | 12:30 PM | 12 minutes |

For the 12:30 PM–2:00 PM visit with a 20-minute meal, the real planner returned a 1:39 PM finish, eight minutes of wait saved, and 21 minutes of remaining buffer. It rejected the 1:45 PM arrival because the expected finish was 2:07 PM.

## Browser checks

The Playwright suite passed against the integrated Gunicorn/Flask app with a disposable SQLite demo database, using desktop Chromium and a 390 × 844 mobile viewport. The three real API test URLs pointed to the same server. Verified navigation, horizontal overflow, keyboard navigation and focus, forecast charts and table fallback, visit planning and calendar export, check-in submission and the public feed, bookings and cancellation, optimization, analytics, notifications, all three scenarios, theme persistence, guide restart, authorized source changes, and authorized demo reset. The advanced live flow recorded no unexpected API failures or browser console errors. Fixture-only checks exercised controlled frontend error handling.

## Preview and deployment checks

Gunicorn started the separate preview database on port 3000. The home page and `GET /api/v1/health` responded successfully. The preview returned `403 admin_disabled` for a demo reset. The frontend loaded its bundled assets without external asset requests in the browser suite. Backend and browser checks ran without external inference credentials.

These tests validate the implementation and deterministic demo outcomes. Campus forecast accuracy and institutional feed integrations require a separate pilot.
