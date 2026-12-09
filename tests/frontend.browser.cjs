// Run against Flask with Playwright and Chromium installed. Mock routes below are test fixtures only.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const base = process.env.QUEUELESS_TEST_URL || "http://127.0.0.1:5000";
const coreURL = process.env.QUEUELESS_CORE_TEST_URL;
const advancedURL = process.env.QUEUELESS_ADVANCED_TEST_URL;
const simulationURL = process.env.QUEUELESS_SCENARIO_TEST_URL;
const adminToken = process.env.QUEUELESS_TEST_ADMIN_TOKEN;
const screenshotPath = process.env.QUEUELESS_SCREENSHOTS;
const demoDate = "2026-12-09";
const at = (hour, minute) => `${demoDate}T${hour}:${minute}:00Z`;

const fixtureSlots = [
  ["07", "00", 82, 12], ["07", "15", 88, 16], ["07", "30", 70, 9],
  ["07", "45", 48, 4], ["08", "00", 56, 6], ["08", "15", 40, 2],
].map(([hour, minute, occupancy_pct, estimated_wait_minutes]) => ({
  starts_at: at(hour, minute), occupancy_pct, estimated_wait_minutes, is_closed: false,
}));

const visitFixture = {
  venue_id: "college-mess",
  recommendation: {
    arrival_at: at("07", "45"), estimated_wait_minutes: 4, finish_at: at("08", "09"),
    departure_at: at("07", "45"), return_at: at("08", "09"), activity_minutes: 20,
    total_elapsed_minutes: 24, deadline_buffer_minutes: 21, expected_occupancy_pct: 48,
    waiting_time_saved_minutes: 8, simulated: true,
  },
  reason: null,
  alternatives: [],
  rejected_slots: [{ arrival_at: at("08", "15"), reason: "deadline_exceeded", expected_finish_at: at("08", "37") }],
};

async function textContains(locator, pattern) {
  await locator.waitFor({ state: "visible" });
  await locator.page().waitForFunction(
    ({ testId, source, flags }) => new RegExp(source, flags).test(document.querySelector(testId)?.textContent),
    { testId: await locator.evaluate((element) => {
      element.dataset.browserTestTarget = "";
      return "[data-browser-test-target]";
    }), source: pattern.source, flags: pattern.flags },
  );
  await locator.evaluate((element) => { delete element.dataset.browserTestTarget; });
}

async function screenshots(page, name) {
  if (!screenshotPath) return;
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${screenshotPath}/${name}.png`, fullPage: true, animations: "disabled" });
}

async function realCore(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  await page.goto(coreURL);
  await page.getByRole("button", { name: "Experience Demo" }).click();
  await page.locator("[data-overview-chart] canvas").waitFor();
  await page.getByText("Good", { exact: true }).first().waitFor();
  await page.getByRole("link", { name: "Plan Visit", exact: true }).click();
  await page.getByRole("button", { name: "Find My Best Time" }).click();
  const result = page.locator(".result-card");
  await textContains(result, /1:15 PM.*4 min estimated wait.*1:39 PM/s);
  await textContains(result, /Waiting time saved8 min/);
  await textContains(result, /Deadline buffer21 min/);
  await textContains(page.getByRole("region", { name: "Infeasible visit times" }), /1:45 PM.*2:07 PM/s);
  await textContains(page.locator("[data-plan-quiet]"), /quiet window:/i);
  await screenshots(page, "planner-core");
  await page.goto(`${coreURL}/#intelligence/college-mess`);
  await textContains(page.locator("[data-prediction]"), /Historical baseline.*Final forecast/s);
  await page.goto(`${coreURL}/#check-ins/library`);
  assert.equal(await page.locator('[name="queue_length"]').isDisabled(), true);
  await page.getByRole("radio", { name: "Very quiet" }).check();
  await page.getByLabel("Seats available (optional)").fill("3");
  await page.getByRole("button", { name: "Submit Check-in" }).click();
  await textContains(page.locator("[data-check-result]"), /Check-in received/);
  await textContains(page.locator("[data-my-reports]"), /Reporter reliability50%/);
  await textContains(page.locator("[data-community-feed]"), /Very quiet.*1 report/s);
  await page.close();
  console.log("Real core API passed: dashboard, 1:15 PM visit, 1:45 PM rejection at 2:07 PM, quiet windows, source diagnostics, and check-in.");
}

async function realAdvanced(browser) {
  const page = await browser.newPage();
  const faults = [];
  page.on("pageerror", (error) => faults.push(error.message));
  page.on("console", (entry) => { if (entry.type() === "error") faults.push(entry.text()); });
  page.on("response", (response) => {
    if (new URL(response.url()).pathname.startsWith("/api/") && response.status() >= 400) {
      faults.push(`${response.status()} ${response.url()}`);
    }
  });
  await page.goto(`${advancedURL}/#booking`);
  await page.locator("[data-reserve]:enabled").first().click();
  await textContains(page.locator("[data-booking-status]"), /Demo reservation confirmed/);
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await textContains(page.locator("[data-booking-status]"), /Reservation canceled/);
  await page.goto(`${advancedURL}/#optimization`);
  await page.getByRole("button", { name: "Run Optimization" }).click();
  await page.locator("[data-calculated-chart] canvas").waitFor();
  await textContains(page.locator("[data-optimization-result]"), /Total visits240/);
  await page.goto(`${advancedURL}/#admin`);
  await textContains(page.locator("[data-admin]"), /Weekday occupancy patterns/);
  if (adminToken) {
    await page.getByLabel("Data source").selectOption("camera");
    await page.getByLabel("Source status").selectOption("false");
    await page.getByLabel("Administrator token").fill(adminToken);
    await page.getByRole("button", { name: "Save source settings" }).click();
    await textContains(page.locator("[data-admin-status]"), /Source settings saved/);
    await page.getByLabel("Administrator token").fill(adminToken);
    await page.getByRole("checkbox", { name: /confirm clearing demo/i }).check();
    await page.getByRole("button", { name: "Reset demo data" }).click();
    await textContains(page.locator("[data-admin-status]"), /Demo data reset/);
  }
  await page.goto(`${advancedURL}/#notifications`);
  await textContains(page.locator("[data-alert-status]"), /forecast and booking channels available/i);
  assert.deepEqual(faults, []);
  await page.close();
  console.log("Real advanced API passed: booking creation and cancellation, optimization, analytics, source controls, demo reset, and notifications.");
}

async function realSimulation(browser) {
  const page = await browser.newPage();
  await page.goto(simulationURL);
  await page.getByRole("button", { name: "Experience Demo" }).click();
  await page.goto(`${simulationURL}/#simulator/college-mess`);
  await page.getByRole("button", { name: "Run Simulation" }).click();
  await page.locator("[data-comparison] canvas").waitFor();
  const result = page.locator("[data-simulation-result]");
  await textContains(result, /Original recommended arrival1:15 PM.*Adjusted recommended arrival1:30 PM.*Adjusted recommended wait7 min/s);
  await page.getByLabel("Scenario").selectOption("early_lecture_release");
  await page.getByRole("button", { name: "Run Simulation" }).click();
  await textContains(result, /Adjusted recommended arrival1:15 PM.*Adjusted recommended wait4 min/s);
  await page.getByLabel("Scenario").selectOption("canteen_closure");
  await page.getByRole("button", { name: "Run Simulation" }).click();
  await textContains(result, /Adjusted recommended arrival12:30 PM.*Adjusted recommended wait12 min/s);
  await page.close();
  console.log("Integrated Flask simulator passed: club event, early lecture, and canteen closure.");
}

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_EXECUTABLE || "/usr/bin/chromium",
    args: ["--no-sandbox"],
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
    const errors = [];
    const remoteAssets = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("request", (request) => {
      if (!request.url().startsWith(base)) remoteAssets.push(request.url());
    });

    await page.goto(base);
    await page.getByRole("heading", { name: "Skip the crowd, not your plans." }).waitFor();
    await page.evaluate(() => document.fonts.ready);
    assert.equal(await page.evaluate(() => window.Chart.version), "4.5.1");
    await screenshots(page, "landing");
    await page.getByRole("link", { name: "Launch QueueLess" }).click();
    await page.locator("[data-overview-chart] canvas").waitFor();
    assert.equal(await page.locator(".facility-card").count(), 5);
    const library = page.locator('.facility-card[data-venue="library"]');
    await library.focus();
    await page.keyboard.press("Enter");
    await page.getByRole("heading", { name: "Library forecast" }).waitFor();
    assert.equal(await page.locator("[data-planner] select").inputValue(), "library");
    assert.equal(await library.evaluate((element) => element === document.activeElement), true);
    await screenshots(page, "campus");

    const sent = { recommendation: [], checkIn: [], simulation: [] };
    await page.route("**/api/v1/venues/*/forecast?*", async (route) => {
      const url = new URL(route.request().url());
      const venue = url.pathname.split("/")[4];
      const from = Date.parse(url.searchParams.get("start"));
      const until = Date.parse(url.searchParams.get("end"));
      await route.fulfill({ json: {
        venue_id: venue, slot_minutes: 15,
        slots: fixtureSlots.filter(({ starts_at }) => Date.parse(starts_at) >= from && Date.parse(starts_at) < until),
      } });
    });
    await page.route("**/api/v1/visits/recommend", async (route) => {
      const payload = route.request().postDataJSON();
      sent.recommendation.push(payload);
      const late = Date.parse(payload.earliest_arrival) >= Date.parse(at("08", "15"));
      await route.fulfill({ json: late
        ? { venue_id: "college-mess", recommendation: null, reason: "no_feasible_slot" }
        : visitFixture });
    });
    await page.route("**/api/v1/venues/*/check-ins", async (route) => {
      const payload = route.request().postDataJSON();
      sent.checkIn.push(payload);
      const body = sent.checkIn.length === 1
        ? { id: 1, venue_id: "canteen", crowd_level: "extremely_crowded", reported_at: at("08", "15") }
        : { error: { code: "invalid_request", message: "Check-in validation failed." } };
      await route.fulfill({ status: sent.checkIn.length === 1 ? 201 : 400, json: body });
    });
    await page.route("**/api/v1/simulations", async (route) => {
      sent.simulation.push(route.request().postDataJSON());
      await route.fulfill({ json: {
        venue_id: "college-mess", slot_minutes: 15, baseline_slots: fixtureSlots,
        simulated_slots: fixtureSlots.map((slot, index) => index === 3 ? { ...slot, occupancy_pct: 63, estimated_wait_minutes: 7 } : slot),
      } });
    });

    await page.getByRole("button", { name: "Start Demo" }).click();
    await page.locator("[data-overview-chart] canvas").waitFor();
    await page.locator(".facility-card .spark").first().waitFor();
    await screenshots(page, "campus-test-fixture");
    const next = page.getByRole("button", { name: "Next", exact: true });
    await next.click();
    await page.locator("[data-forecast-chart] canvas").waitFor();
    await page.getByText("View forecast data").click();
    await page.getByRole("button", { name: "1:15 PM", exact: true }).click();
    await textContains(page.locator("[data-selected-slot]"), /48% occupancy/);
    await page.getByRole("button", { name: "Load Weekly Forecast" }).click();
    await page.getByRole("region", { name: "Weekly occupancy table" }).waitFor();
    await next.click();
    await page.getByRole("heading", { name: "Data Intelligence" }).waitFor();
    await page.getByRole("button", { name: /academic schedules/i }).click();
    await textContains(page.locator("[data-fusion]"), /class changes/i);

    await next.click();
    await page.getByRole("button", { name: "Find My Best Time" }).click();
    await textContains(page.locator(".result-card"), /1:15 PM.*4 min estimated wait.*1:39 PM/s);
    await textContains(page.locator(".result-card"), /Expected occupancy48%/);
    await textContains(page.locator(".result-card"), /Waiting time saved8 min/);
    await textContains(page.getByRole("region", { name: "Infeasible visit times" }), /1:45 PM.*2:07 PM/s);
    await textContains(page.locator(".result-card"), /Deadline buffer21 min/);
    assert.deepEqual(sent.recommendation[0], {
      venue_id: "college-mess",
      earliest_arrival: "2026-12-09T07:00:00Z",
      finish_by: "2026-12-09T08:30:00Z",
      visit_minutes: 20,
      outbound_travel_minutes: 0,
      return_travel_minutes: 0,
    });
    await page.getByRole("button", { name: "Save plan" }).click();
    await textContains(page.locator("[data-saved-plans]"), /College Mess/);
    const [download] = await Promise.all([
      page.waitForEvent("download"), page.getByRole("button", { name: "Export .ics" }).click(),
    ]);
    assert.equal(download.suggestedFilename(), "queueless-visit.ics");
    await screenshots(page, "planner-test-fixture");
    await next.click();
    await page.getByText("Inspect the recommended arrival").waitFor();
    await page.locator(".result-card").waitFor();
    await next.click();
    await page.getByLabel("Earliest available").fill("2026-12-09T13:45");
    await page.getByRole("button", { name: "Find My Best Time" }).click();
    await textContains(page.locator("[data-result]"), /no slot fits/i);
    assert.equal(sent.recommendation[1].earliest_arrival, "2026-12-09T08:15:00Z");
    assert.equal(sent.recommendation[1].visit_minutes, 20);
    await next.click();

    await page.getByRole("button", { name: "Run Simulation" }).click();
    await page.locator("[data-comparison] canvas").waitFor();
    assert.equal(sent.simulation[0].adjustments[0].additional_visitors, 28);
    await page.getByRole("button", { name: "Wait", exact: true }).click();
    await page.getByRole("img", { name: /original and adjusted wait/i }).waitFor();
    await page.getByRole("button", { name: "Reset", exact: true }).click();
    await textContains(page.locator("[data-simulation-result]"), /choose a scenario/i);
    await page.getByRole("button", { name: "Restart Guide" }).click();
    await page.getByText("Guided demo · Step 1 of 10").waitFor();

    // Check-in validation and server confirmations, outside the guided demo.
    await page.goto(`${base}/#check-ins/canteen`);
    await page.getByRole("radio", { name: "Extremely crowded" }).check();
    await page.getByRole("button", { name: "Submit Check-in" }).click();
    await textContains(page.locator("[data-check-result]"), /Check-in received/);
    assert.deepEqual(sent.checkIn[0], { crowd_level: "extremely_crowded" });
    await page.getByRole("radio", { name: "Quiet", exact: true }).check();
    await page.getByRole("button", { name: "Submit Check-in" }).click();
    await textContains(page.locator("[data-check-result]"), /validation failed/);

    for (const [route, heading] of [
      ["booking", "Sports Booking"], ["optimization", "Crowd Optimization"], ["admin", "Admin Dashboard"],
      ["technical", "Under the Hood"], ["notifications", "Notifications"], ["locations/brew-bakes", "Brew Bakes"],
    ]) {
      await page.goto(`${base}/#${route}`);
      await page.getByRole("heading", { name: heading, level: 1 }).waitFor();
    }

    await page.goto(`${base}/#settings`);
    await page.getByLabel("Theme").selectOption("light");
    await page.getByRole("button", { name: "Save Settings" }).click();
    await page.reload();
    assert.equal(await page.locator("html").getAttribute("data-theme"), "light");

    const fallback = await browser.newPage();
    await fallback.route("**/static/vendor/chart.js-4.5.1.min.js", (route) => route.abort());
    await fallback.goto(`${base}/#optimization`);
    await fallback.getByRole("table").waitFor();
    assert.equal(await fallback.locator(".chart-stage").isVisible(), false);

    const mobile = await browser.newPage({
      viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, reducedMotion: "reduce",
    });
    for (const route of ["", "overview", "locations/library", "planner", "forecast", "booking", "check-ins",
      "intelligence", "simulator", "optimization", "notifications", "technical", "admin", "settings"]) {
      await mobile.goto(`${base}/#${route}`);
      await mobile.locator("main:visible").waitFor();
      const { width, documentWidth } = await mobile.evaluate(() => ({
        width: window.innerWidth, documentWidth: document.documentElement.scrollWidth,
      }));
      assert.ok(documentWidth <= width, `Horizontal overflow at ${route}: ${documentWidth} > ${width}`);
    }
    await mobile.getByRole("button", { name: "Open navigation" }).tap();
    assert.equal(await mobile.locator("#menu-toggle").getAttribute("aria-expanded"), "true");
    await mobile.keyboard.press("Escape");
    assert.equal(await mobile.locator("#menu-toggle").getAttribute("aria-expanded"), "false");
    assert.equal(await mobile.locator("#menu-toggle").evaluate((element) => element === document.activeElement), true);
    await mobile.getByRole("button", { name: "Open navigation" }).tap();
    await mobile.getByRole("link", { name: "Overview", exact: true }).tap();
    await mobile.getByRole("heading", { name: "Campus Overview" }).waitFor();
    await screenshots(mobile, "mobile-campus");
    assert.deepEqual(errors, []);
    assert.deepEqual(remoteAssets, []);
    if (coreURL) await realCore(browser);
    if (advancedURL) await realAdvanced(browser);
    if (simulationURL) await realSimulation(browser);
    console.log("Chromium passed: navigation, overflow, keyboard, forecast/table, planner/export, check-in, simulation, settings, and demo reset.");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
