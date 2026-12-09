# QueueLess frontend handoff

## Screens

| Screen | Behavior |
| --- | --- |
| Landing | Responsive branding, five facility links, the 24-student redistribution illustration, eight source categories, an interactive API forecast preview, and the guided demo entry point |
| Campus Overview and Locations | Five dedicated venue views, shared facility selection, a three-column dashboard, occupancy trends, API quiet windows, facility-specific waits, campus schematic, and links to forecast, planning and check-ins |
| Smart Visit Planner | Backend-authoritative arrival, travel, activity, finish and buffer, quiet-window lookup, ranked alternatives, rejection reasons, device-local plans and calendar export |
| Crowd Forecast | Date and range controls, historical baseline and recent projection where supplied, forecast occupancy and waits, peaks, quiet windows, weekly comparisons and keyboard-accessible tables |
| Data Intelligence | Eight source categories, venue-specific freshness, reliability, effective weights, simulated labels, signal flow and prediction explanations |
| Community Check-ins | Five report levels, optional aggregate queue, wait and seating inputs, error handling, private reporter score and local receipts |
| Sports Booking | Demonstration availability, activity and date selection, party size, authenticated creation and cancellation, reservations for the current browser tab |
| What-if Simulator | Nine scenario types, severity, occupancy, service and capacity controls, original and adjusted charts and plans, and an explicit adapter availability state |
| Crowd Optimization | Presentation's labeled 240-visit illustration, flexible-visitor and capacity controls, separate 15-minute backend-calculated results and unassigned demand |
| Admin Dashboard | Read-only aggregate analytics, historical weekday heatmap, peaks, capacity, rates, source health, queue estimates and demo booking totals |
| Technical Innovation | Implemented and planned capabilities, formulas, and links to the working forecast interface |
| Notifications and Settings | Backend alert channels, bounded seen IDs, local theme and facility preferences, and per-channel alert preferences |
| Guided Demo | Ten steps with a fixed 12:30 PM IST planning input. Reset restarts the guide and clears frontend API cache. The privileged database reset stays server-side. |

## Architecture

Flask serves the landing and application shell from `/`. Hash navigation keeps page and venue links shareable without adding Flask registrations. `home.js` coordinates navigation and the demo. `api.js` is the only fetch client. Feature modules own page rendering and use shared controls, formatters and chart helpers. Chart.js 4.5.1 and Inter are bundled with their licenses. They work without a CDN request.

API timestamps are UTC RFC 3339 strings with seconds and no fractional seconds. Labels and date controls use the campus timezone, Asia/Kolkata. Access to private check-in reliability uses the backend's browser cookie. Demo booking ownership uses the opaque token from the booking endpoint. The frontend keeps it in session storage for same-tab reloads and sends it only to booking requests. It does not display or log it. Plans, report receipts, alert preferences and seen alert IDs are kept on the device. The charting layer displays API values and preserves null estimates.

## API dependencies

| Area | Backend |
| --- | --- |
| Catalog | Shared `GET /api/v1/venues` |
| Dashboard and forecast | Core `GET /api/v1/dashboard`, venue `/forecast` and `/quiet-windows` |
| Planner and reports | Core `POST /api/v1/visits/recommend`, venue `/check-ins`, `GET /api/v1/reporters/me` |
| Source diagnostics | Core `GET /api/v1/sources?venue_id=…` and forecast explanations |
| Sports reservations | Phase A `GET/POST /api/v1/bookings` and `DELETE /api/v1/bookings/{id}` |
| Simulation and optimization | Phase A `POST /api/v1/simulations` and `POST /api/v1/redistribute` |
| Analytics and alerts | Phase A `GET /api/v1/analytics` and `GET /api/v1/notifications` |

Reviewed the core handoff at `1d7fc27` and the advanced handoff at `0abce56`. Bring the teammate changes together through the team's normal review process. Phase A returns `core_unavailable` for simulations until Developer 1 and Developer 3 wire `ADVANCED_CORE_ADAPTER`. Forecast-based notifications and analytics queue trends have the same dependency. Booking demand needs the agreed projection integration before reservations affect core forecasts.

Use the core backend's seeded demo through its documented `init-db` command. The lunch plan and rejection are backend computations. The committed frontend has no runtime mocks or mock switch. Only the Playwright test intercepts selected requests, and normal Flask startup leaves those fixtures disabled. The public arrival-flow illustration and the separate presentation comparison are labeled visual examples.

## Verification

- Shared architecture unittest suite passed all 3 tests. JavaScript module syntax checks and `git diff --check` passed.
- Desktop Chromium and mobile Chromium emulation passed navigation, dashboard location changes, keyboard focus, horizontal overflow, accessible chart fallback, plan save and calendar export, check-in validation, and theme persistence.
- Tested the frontend against the real core branch in a disposable checkout. The 12:30 PM–2:00 PM planner returned 1:15 PM arrival, 4 minutes waiting, 20 minutes of activity, 1:39 PM finish, 8 minutes saved and 21 minutes of buffer. The rejected 1:45 PM arrival displayed a 2:07 PM expected finish. Current coverage, source diagnostics, quiet windows, and report submission also passed.
- Tested the frontend against the real advanced branch in a separate disposable checkout. Booking creation and cancellation, redistribution, and read-only analytics passed. Verified the simulator's unavailable state without a production core adapter and original/adjusted recommendations with Developer 3's published synthetic `PresentationAdapter`. That adapter was loaded only in an isolated test process.
- Core and advanced unittest suites passed 24 and 18 tests, respectively, with the frontend overlaid and their shell smoke test pointed at the vendored Chart.js file.

Run the browser smoke suite with Flask listening on port 5000 and Playwright available to Node. Set `CHROMIUM_EXECUTABLE` if Chromium is installed elsewhere.

```sh
node tests/frontend.browser.cjs
```

Optional environment variables are `QUEUELESS_TEST_URL` for a different baseline URL, `QUEUELESS_CORE_TEST_URL` for a seeded disposable core app, `QUEUELESS_ADVANCED_TEST_URL` for a disposable advanced app, and `QUEUELESS_SCENARIO_TEST_URL` for the advanced app with the teammate presentation adapter. The integration checks create a test check-in and create then cancel a test reservation. Use disposable databases.

## Remaining integration

- Authorized controls for source switches and demo database reset require a server-side administrator session or broker. The existing bearer token belongs on the server. Administrative settings writes, event management, CSV and campus booking production integrations have no agreed UI-safe contract.
- The core check-in contract has no anonymous report feed or per-report verification history. The device can show its accepted receipts and the backend's aggregate verified count. Seating, reserved capacity and activity information appear where returned by their documented endpoints.
- The default campus threshold labels use app display bands under 50% for low and 75% or above for high. Quiet windows use backend thresholds. Threshold colors and source coverage describe estimates and do not represent measured model accuracy.
- The guide can replay the deterministic core lunch scenario on the seeded branch. A single deployment with all ten backed steps requires the teammate branches and adapter integration above. Resetting the guide does not cancel demo reservations or reset the shared database.
