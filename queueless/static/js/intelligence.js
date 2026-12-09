import { api } from "./api.js";
import { clearBookingOwner } from "./bookings.js";
import {
  VENUES, apiTime, crowd, dated, demoTime, duration, escape, failure, floorSlot, getVenue, icon, link, loading,
  field, locationField, notice, page, pairs, panelHead, percent, readLocal, shift, tile, time, writeLocal,
} from "./ui.js";

const sources = [
  ["pin", "GPS and geofencing", "Campus facilities", "Aggregate arrivals or presence within an authorized area."],
  ["users", "Community feedback", "All five facilities", "Anonymous, voluntary crowd-level reports."],
  ["route", "Entry and exit scanning records", "Library, Sports Block", "Binned entry and exit totals."],
  ["calendar", "Online sports booking records", "Sports Block", "Demand from reserved activity slots."],
  ["signal", "Camera-based people counts", "Campus facilities", "Aggregate headcounts at approved locations."],
  ["shield", "Authorized college administrative records", "Campus facilities", "Facility capacities, operating hours, and service settings."],
  ["coffee", "Aggregate payment and order activity", "College Mess, Canteen, Brew Bakes", "Binned transactions and order volume."],
  ["book", "Academic schedules", "Campus facilities", "Class changes and shared schedule patterns."],
];

const sourceIds = ["gps", "community", "scanning", "bookings", "camera", "college_records", "payments", "academic"];
const signedPoints = (value) => Number.isFinite(value) ? `${value > 0 ? "+" : ""}${value} pp` : "Unavailable";
const ratio = (value) => Number.isFinite(value) ? percent(100 * value) : "Unavailable";
const statusLabels = {
  available: "Available", configured: "Configured", used: "Contributing", stale: "Stale",
  unavailable: "Unavailable", disabled: "Disabled", sparse: "Sparse reports", queue_only: "Queue signal",
  insufficient_quality: "Insufficient quality",
};
const statusFor = (signal) => signal ? `${statusLabels[signal.status] ?? "Unavailable"}${signal.simulated ? " · Simulated" : ""}` : "Status unavailable";

function cafeDataExample() {
  const capacity = 40;
  const openingCount = 24;
  const intervals = [
    { time: "12:30 PM", entries: 10, exits: 4 },
    { time: "12:45 PM", entries: 8, exits: 6 },
    { time: "1:00 PM", entries: 3, exits: 11 },
  ];
  let inside = openingCount;
  const readings = intervals.map(({ time, entries, exits }) => {
    const start = inside;
    inside += entries - exits;
    return { time, entries, exits, start, inside, occupancy: percent(100 * inside / capacity) };
  });
  const worked = readings[1];

  return `<section id="cafe-data-example" class="panel panel-pad result" data-cafe-example aria-labelledby="cafe-example-title" tabindex="-1">
    <span class="pill accent">Synthetic example</span>
    <h2 id="cafe-example-title">How café counts become occupancy data</h2>
    <p>In a Delhi café pilot, staff could take an opening headcount and record entries and exits every 15 minutes.
      For this example, assume a capacity of ${capacity} people and an opening headcount of ${openingCount} at 12:15 PM.
      The counts below were created for the demo.</p>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Café entry and exit example">
      <table>
        <thead><tr><th scope="col">Interval ends (IST)</th><th scope="col">Inside at start</th>
          <th scope="col">Entered</th><th scope="col">Exited</th><th scope="col">Inside at end</th><th scope="col">Occupancy</th></tr></thead>
        <tbody>${readings.map((row) => `<tr>
          <th scope="row">${row.time}</th><td>${row.start}</td><td>${row.entries}</td><td>${row.exits}</td>
          <td>${row.inside}</td><td>${row.occupancy}</td>
        </tr>`).join("")}</tbody>
      </table>
    </div>
    <p>At ${worked.time}, ${worked.start} people inside + ${worked.entries} entries − ${worked.exits} exits
      = ${worked.inside} people. ${worked.inside} ÷ ${capacity} × 100 = <strong>${worked.occupancy} occupancy</strong>.</p>
    <h3>How this would work on campus</h3>
    <p>A College Mess or Library could supply the same aggregate counts, timestamps, and venue capacity.
      QueueLess can convert those counts into occupancy observations using its entry-and-exit adapter.
      Observations collected across multiple days build a historical baseline for future forecasts.</p>
  </section>`;
}

export function intelligence(target, context) {
  target.innerHTML = `${page("Data Intelligence", "Inspect the eight source categories and how aggregate signals could support each estimate.",
    '<button type="button" class="button" data-show-cafe-example>See café data example</button>')}
    <div class="panel panel-pad intelligence-controls"><form class="form-grid">${locationField(context.venue)}</form><div data-source-status aria-live="polite"></div></div>
    <div class="split">
      <div class="source-list" aria-label="Data source categories">
        ${sources.map(([symbol, name], index) => `<button type="button" class="panel panel-pad source-button" data-source="${index}" aria-pressed="${index === 1}">
          <span class="source-title">${tile(symbol)}<strong>${name}</strong></span><span class="pill" data-source-badge>Status unavailable</span>
        </button>`).join("")}
      </div>
      <div class="stack">
        <section class="panel panel-pad">${panelHead("Data fusion", "Conceptual signal path. Choose a source to inspect it.", "layers")}<div class="fusion-flow" data-fusion aria-live="polite"></div></section>
        <section class="panel panel-pad">${panelHead("Why this prediction?", "Forecast breakdown by source and adjustment", "info")}
          <div data-prediction aria-live="polite"></div>
          <p class="small">Authorized operators can change source settings from the Admin Dashboard.</p>
        </section>
      </div>
    </div>
    ${cafeDataExample()}`;

  let selected = 1;
  let activeSignals = new Map();
  let version = 0;
  const form = target.querySelector("form");
  function source(index) {
    selected = index;
    const [symbol, name, venues, note] = sources[index];
    const signal = activeSignals.get(sourceIds[index]);
    target.querySelector("[data-fusion]").innerHTML = `<div><div class="source-title">${tile(symbol)}<h3>${name}</h3></div><p>${note}</p>
      ${pairs([
        ["Relevant locations", venues], ["Availability", statusFor(signal)], ["Latest aggregate", percent(signal?.occupancy_pct)],
        ...(Number.isFinite(signal?.active_reservations) ? [["Active reservations", signal.active_reservations]] : []),
        ...(Number.isFinite(signal?.pattern_count) ? [["Schedule patterns", signal.pattern_count]] : []),
        ["Last updated", dated(signal?.observed_at)], ["Reliability", ratio(signal?.base_reliability)],
        ["Effective weight", ratio(signal?.effective_weight)], ["Contribution", signedPoints(signal?.fused_contribution_pct)],
        ["Data type", signal?.simulated ? "Simulated data" : signal?.observed_at ? "Aggregate observation" : "Planned or unavailable"],
      ])}</div>
      ${icon("arrow")}<div><strong>Data fusion</strong><p>Combine eligible aggregate signals by venue and time.</p></div>
      ${icon("arrow")}<div><strong>Crowd forecast</strong><p>Send the expected occupancy and wait to the dashboard.</p></div>`;
    for (const button of target.querySelectorAll("[data-source]")) {
      const id = Number(button.dataset.source);
      button.setAttribute("aria-pressed", String(id === index));
      button.querySelector("[data-source-badge]").textContent = statusFor(activeSignals.get(sourceIds[id]));
    }
  }
  async function load() {
    const id = form.elements.venue.value;
    const latest = ++version;
    context.select(id);
    activeSignals = new Map();
    source(selected);
    const status = target.querySelector("[data-source-status]");
    const prediction = target.querySelector("[data-prediction]");
    status.innerHTML = loading("Loading source diagnostics");
    prediction.replaceChildren();
    const slot = floorSlot(context.demo ? demoTime : Date.now());
    const [signals, forecast] = await Promise.allSettled([
      api.sources(id), api.forecast(id, apiTime(slot), apiTime(shift(slot, 15))),
    ]);
    if (!target.isConnected || version !== latest) return;
    if (signals.status === "fulfilled") {
      activeSignals = new Map(signals.value.sources.map((item) => [item.source, item]));
      status.replaceChildren();
    } else status.innerHTML = failure(signals.reason, "Source diagnostics unavailable", "sources");
    source(selected);
    if (forecast.status === "rejected") {
      prediction.innerHTML = failure(forecast.reason, "Forecast breakdown unavailable", "sources");
      return;
    }
    const details = forecast.value.slots[0]?.explanation;
    prediction.innerHTML = details ? `${details.simulated ? '<span class="pill accent">Simulated data</span>' : ""}
      ${pairs([["Historical baseline", percent(details.historical_baseline_pct)], ["Recent contribution", signedPoints(details.recent_contribution_pp)],
        ["Historical weight", ratio(details.historical_weight)], ["Recent weight", ratio(details.recent_weight)],
        ["Academic impact", signedPoints(details.academic_adjustment_pp)], ["Booking demand", details.booking_expected_attendance ?? "Unavailable"],
        ["Event adjustment", signedPoints(details.event_adjustment_pp)], ["Final forecast", percent(details.final_estimate_pct)]])}
      <p>${escape(details.summary)}</p>
      ${details.sources?.length ? `<details><summary>Show source weights</summary>${pairs(details.sources.map((signal) => [
        sources[sourceIds.indexOf(signal.source)]?.[1] ?? signal.source, ratio(signal.effective_weight),
      ]))}</details>` : ""}`
      : notice("Forecast breakdown unavailable", "The selected slot does not include signal contributions.");
  }

  target.addEventListener("click", (event) => {
    if (event.target.closest("[data-show-cafe-example]")) {
      const example = target.querySelector("[data-cafe-example]");
      example.scrollIntoView();
      example.focus({ preventScroll: true });
    }
    const button = event.target.closest("[data-source]");
    if (button) source(Number(button.dataset.source));
    if (event.target.closest('[data-retry="sources"]')) load();
  });
  form.addEventListener("change", load);
  load();
}

const algorithms = [
  ["Source and reporter reliability", "The core service weights direct inputs by reliability, freshness, coverage, and observation quality. A private reporter score starts at 50% and updates against independently verified counts.", "weight = reliability × freshness × coverage × quality"],
  ["Multi-source fusion and forecasting", "For a 15-minute campus slot, the design combines a historical weekday average with usable recent reports and a signed event adjustment. Sparse reports favor history. With neither signal, the estimate is unavailable.", "Illustrative example · clip(0.7 × 45% + 0.3 × 55% + 0 pp) = 48%"],
  ["Queue estimation", "The design divides estimated people ahead by the service rate, then rounds up to a whole minute. Seat availability and room occupancy are distinct from the line.", "wait = ceil(people_ahead ÷ served_per_minute)"],
  ["Constraint-based visit scheduling", "The API contract ranks open slots with known waits. A slot is feasible when the activity finishes within the available window. The planner adjusts the request window for the two walks.", "feasible if arrival + wait + activity ≤ finish_by\nrank feasible slots by (wait, arrival)"],
  ["Quiet-window duration", "The core service joins consecutive open slots below the occupancy threshold. Missing estimates and closures break the window.", "duration = contiguous slots × 15 minutes"],
  ["Capacity-aware redistribution", "The advanced service places fixed visits before flexible visits. It evaluates each flexible visit against capacity over its full duration and reports unassigned demand.", "place fixed visits → rank flexible visits → check slot capacity → minimize pressure"],
  ["What-if simulation", "The simulation contract compares a baseline with hypothetical percentage-point adjustments. Overlapping deltas add before clipping, and a closure takes precedence. The scenario keeps baseline data intact.", "adjusted = clip(baseline + sum(active_deltas), 0%, 100%)"],
];

export function technical(target) {
  target.innerHTML = `${page("Under the Hood", "QueueLess · original technical design",
    link("forecast", "Explore Forecasts", "chart"), "Technical Innovation")}
    <section class="panel panel-pad">
      ${panelHead("Independent Python architecture", "QueueLess uses Flask, SQLite, versioned JSON, and locally bundled Chart.js.", "code")}
      <p>QueueLess uses deterministic Python calculations and no external LLM inference. The core backend implements estimation and visit scheduling. The advanced backend implements booking and redistribution, and uses the same core forecast and planner for what-if comparisons.</p>
      <ol class="workflow"><li>${icon("grid")} Student interface</li><li>${icon("route")} Flask API</li><li>${icon("chart")} Forecast & planner design</li><li>${icon("layers")} SQLite records</li><li>${icon("chart")} Chart.js charts</li></ol>
    </section>
    <div class="cards-three">${algorithms.map(([title, text, formula]) => `<section class="panel panel-pad"><h2>${title}</h2>
      ${formula ? `<code class="function-note">${escape(formula).replaceAll("\n", "<br>")}</code>` : ""}<p>${text}</p></section>`).join("")}</div>`;
}

export function admin(target) {
  target.innerHTML = `${page("Admin Dashboard", "Read-only aggregate campus analytics and demo activity.")}
    <section class="panel panel-pad">
      ${panelHead("Campus operations", "Last seven days", "shield")}
      <form class="form-grid">${locationField("college-mess")}</form>
      <div class="result" data-admin aria-live="polite"></div>
    </section>
    <section class="panel panel-pad">
      ${panelHead("Authorized controls", "Use the administrator token issued for this instance.", "settings")}
      <form class="form-grid" data-admin-controls>
        ${field("Administrator token", '<input name="token" type="password" autocomplete="off" required>', true)}
        ${field("Data source", '<select name="source" disabled><option>Loading…</option></select>')}
        ${field("Source status", '<select name="enabled"><option value="true">Enabled</option><option value="false">Disabled</option></select>')}
        ${field("Base reliability (0–1)", '<input name="reliability" type="number" min="0" max="1" step="any">')}
        <div class="actions full">
          <button class="button button-primary" type="submit" value="save">Save source settings</button>
          <button class="button" type="submit" value="reset">Reset demo data</button>
        </div>
        <label class="full"><input name="confirm_reset" type="checkbox"> Confirm clearing demo reports, bookings and source overrides</label>
      </form>
      <div class="result" data-admin-status aria-live="polite"></div>
    </section>`;
  const output = target.querySelector("[data-admin]");
  const select = target.querySelector("select");
  const form = target.querySelector("[data-admin-controls]");
  const adminStatus = target.querySelector("[data-admin-status]");
  let sourceSettings = [];

  function showSource() {
    const item = sourceSettings.find((entry) => entry.source === form.elements.source.value);
    if (!item) return;
    form.elements.enabled.value = String(item.enabled);
    form.elements.reliability.value = item.base_reliability;
  }

  async function loadSources() {
    try {
      sourceSettings = (await api.sourceSettings()).sources;
      const source = form.elements.source;
      const active = source.value;
      source.innerHTML = sourceSettings.map((entry) =>
        `<option value="${escape(entry.source)}">${escape(entry.source.replaceAll("_", " "))}</option>`).join("");
      if (sourceSettings.some((entry) => entry.source === active)) source.value = active;
      source.disabled = false;
      showSource();
    } catch (error) {
      if (target.isConnected) adminStatus.innerHTML = failure(error, "Source settings unavailable");
    }
  }

  form.elements.source.addEventListener("change", showSource);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const reset = event.submitter?.value === "reset";
    if (reset && !form.elements.confirm_reset.checked) {
      adminStatus.innerHTML = notice("Confirm the demo reset", "Check the confirmation box to proceed.");
      return;
    }
    if (!reset && form.elements.source.disabled) return;
    const token = form.elements.token.value;
    form.elements.token.value = "";
    const buttons = [...form.querySelectorAll("button")];
    for (const button of buttons) button.disabled = true;
    try {
      if (reset) {
        await api.resetDemo(token);
        clearBookingOwner();
        writeLocal("reports", []);
        writeLocal("seen-alerts", []);
        form.elements.confirm_reset.checked = false;
      } else {
        const reliability = form.elements.reliability.value;
        await api.updateSource(form.elements.source.value, {
          enabled: form.elements.enabled.value === "true",
          ...(reliability === "" ? {} : { base_reliability: Number(reliability) }),
        }, token);
      }
      api.refresh();
      if (target.isConnected) {
        await Promise.all([load(), loadSources()]);
        adminStatus.innerHTML = notice(reset ? "Demo data reset" : "Source settings saved",
          reset ? "The synthetic dataset and default source settings are ready." : "Forecasts will use the updated settings.");
      }
    } catch (error) {
      if (target.isConnected) adminStatus.innerHTML = failure(error, "Administrative action failed");
    } finally {
      for (const button of buttons) button.disabled = false;
    }
  });
  loadSources();
  let data;
  function render() {
    const venue = data?.venues.find((item) => item.venue_id === select.value);
    if (!venue) return;
    const pair = (key) => {
      const health = venue.source_health[key];
      return health?.last_signal_at ? `${health.status === "stale" ? "Stale" : "Available"} · ${dated(health.last_signal_at)}` : "Unavailable";
    };
    const historic = venue.historical_patterns;
    const historyTimes = [...new Set(historic.map((item) => item.campus_time))].sort();
    const weekdayPatterns = new Map(historic.map((item) => [`${item.weekday}-${item.campus_time}`, item]));
    const week = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const queue = venue.estimated_queue_trend;
    const booking = data.sports_booking_activity?.activities ?? [];
    output.innerHTML = `${pairs([
      ["Capacity", venue.capacity ?? "Unconfigured"], ["Service rate per minute", venue.service_rate_per_minute ?? "Unconfigured"],
      ["Historical peak", venue.peak_people ?? "Unavailable"], ["First peak in range", dated(venue.peak_slots?.[0])],
      ["Most recent occupancy sample", venue.occupancy_samples.at(-1)?.people_count ?? "Unavailable"],
      ["Occupancy source", pair("occupancy_samples")], ["Community source", pair("community_reports")],
      ["Upcoming queue trend", data.queue_forecast_available ? "Available" : "Unavailable"],
      ["Illustrative peak reduction", percent(data.illustrative_optimization_impact?.peak_reduction_pct)],
    ])}
    <div class="stack">
      <section class="panel panel-pad">${panelHead("Weekday occupancy patterns", "Averages use recorded aggregate headcounts.", "chart")}
        ${historic.length ? `<div class="table-wrap" tabindex="0" role="region" aria-label="Historical weekly occupancy heatmap"><table><thead>
          <tr><th scope="col">IST</th>${week.map((name) => `<th scope="col">${name}</th>`).join("")}</tr></thead>
          <tbody>${historyTimes.map((stamp) => `<tr><th scope="row">${escape(stamp)}</th>${week.map((_, index) => {
            const item = weekdayPatterns.get(`${index}-${stamp}`);
            const occupancy = venue.capacity && item ? 100 * item.mean_people / venue.capacity : null;
            return `<td class="heat-cell tone-${crowd({ occupancy_pct: occupancy })[1]}"${item ? ` title="${escape(item.sample_count)} recorded samples"` : ""}>${item ? escape(item.mean_people) : "—"}</td>`;
          }).join("")}</tr>`).join("")}</tbody></table></div>`
          : notice("No historical counts in this range", "Recorded campus headcounts are needed for historical patterns.")}</section>
      <section class="panel panel-pad">${panelHead("Upcoming queue estimates", "", "up")}
        ${queue.length ? pairs(queue.map((slot) => [time(slot.starts_at), slot.is_closed ? "Closed" : duration(slot.estimated_wait_minutes)]))
          : notice("Queue estimates unavailable", "This deployment does not return projected queue trends.")}</section>
      <section class="panel panel-pad">${panelHead("Demo sports booking activity", "", "calendar")}
        ${booking.length ? pairs(booking.map((item) => [item.activity, `${item.bookings} bookings · ${item.reserved_places} reserved · ${item.cancelled} canceled`]))
          : notice("No bookings in the analytics range", "Accepted demo reservations appear in their scheduled date range.")}</section>
    </div>`;
  }
  async function load() {
    output.innerHTML = loading("Loading aggregate analytics");
    try {
      data = await api.analytics();
      if (target.isConnected) render();
    } catch (error) {
      if (target.isConnected) output.innerHTML = failure(error, "Analytics unavailable", "analytics");
    }
  }
  select.addEventListener("change", render);
  target.addEventListener("click", (event) => { if (event.target.closest('[data-retry="analytics"]')) load(); });
  load();
}

const alertTypes = [
  ["congestion", "Upcoming congestion"], ["quiet", "Quiet windows"], ["booking", "Booking availability"],
  ["changed", "Changed recommendations"], ["capacity", "Facility capacity"],
];

function preferences() {
  const initial = { theme: "dark", favorite: "college-mess", alerts: Object.fromEntries(alertTypes.map(([id]) => [id, true])) };
  const saved = readLocal("preferences", initial);
  return { ...initial, ...saved, alerts: { ...initial.alerts, ...saved?.alerts } };
}

export function getPreferences() { return preferences(); }

const alertPreference = {
  mess_increase: "congestion", quieter_period: "quiet", demo_booking_available: "booking",
  event_changed_arrival: "changed", near_capacity: "capacity",
};

export function notifications(target) {
  target.innerHTML = `${page("Notifications", "Read campus and demo booking alerts in QueueLess.", link("settings", "Preferences", "settings"))}
    <div class="split">
      <section class="panel panel-pad">${panelHead("Campus alerts", "Campus time (IST)", "bell")}<div data-notifications aria-live="polite"></div></section>
      <section class="panel panel-pad">${panelHead("Alert channels", "In-app notifications", "info")}
        ${pairs(alertTypes.map(([key, label]) => [label, preferences().alerts[key] ? "Enabled" : "Paused"]))}
        <p class="small" data-alert-status></p>
      </section>
    </div>`;

  const output = target.querySelector("[data-notifications]");
  const seen = readLocal("seen-alerts", []);
  let dismissed = Array.isArray(seen) ? seen.filter((value) => typeof value === "string").slice(0, 100) : [];
  let alerts = [];
  const saved = readLocal("plans", []);
  const plan = Array.isArray(saved) ? saved.find((item) => item.request && Date.parse(item.request.finish_by) > Date.now()) : undefined;
  const channel = preferences().alerts;

  function render() {
    output.innerHTML = alerts.length ? `<ul class="empty-list">${alerts.map((item, index) => `<li class="notice book-row"><div>
      <strong>${getVenue(item.venue_id).name} · ${dated(item.starts_at)}</strong>
      <p>${escape(item.message)}</p>${item.simulated ? '<span class="pill">Demo data</span>' : ""}</div>
      <button type="button" class="button button-small" data-dismiss="${index}">Mark read</button></li>`).join("")}</ul>`
      : notice("You're caught up", "New supported alerts will appear here.");
  }

  async function load() {
    output.innerHTML = loading("Checking campus alerts");
    const query = new URLSearchParams(plan && channel.changed ? plan.request : {});
    for (const id of dismissed) query.append("seen", id);
    try {
      const data = await api.notifications(query);
      if (!target.isConnected) return;
      alerts = [...new Map(data.notifications.filter((item) => channel[alertPreference[item.kind]]).map((item) => [item.id, item])).values()];
      target.querySelector("[data-alert-status]").textContent = data.forecast_alerts_available
        ? "Forecast and booking channels available."
        : "Forecast-based alerts are unavailable.";
      render();
    } catch (error) {
      if (target.isConnected) output.innerHTML = failure(error, "Campus alerts unavailable", "notifications");
    }
  }
  target.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (button?.dataset.retry === "notifications") load();
    if (button?.dataset.dismiss === undefined) return;
    const [item] = alerts.splice(Number(button.dataset.dismiss), 1);
    dismissed = [item.id, ...dismissed].slice(0, 100);
    writeLocal("seen-alerts", dismissed);
    render();
    output.querySelector("button")?.focus();
  });
  load();
}

export function settings(target, context) {
  const chosen = preferences();
  target.innerHTML = `${page("Settings", "Choose how QueueLess appears and what you see first. Settings stay on this device.")}
    <section class="panel panel-pad">
      ${panelHead("Campus experience", "", "settings")}
      <form class="form-grid">
        <label class="field"><span>Theme</span><select name="theme"><option value="dark">Dark</option><option value="light">Light</option></select></label>
        <label class="field"><span>Favorite facility</span><select name="favorite">${VENUES.map(({ id, name }) => `<option value="${id}">${name}</option>`).join("")}</select></label>
        <fieldset class="full"><legend>Notification preferences</legend>
          <div class="selection-row">${alertTypes.map(([id, label]) => `<label class="radio-card"><input type="checkbox" name="alert" value="${id}">${label}</label>`).join("")}</div>
        </fieldset>
        <button class="button button-primary" type="submit">${icon("check")} Save Settings</button>
      </form>
      <div class="result" data-settings-result aria-live="polite"></div>
    </section>`;
  const form = target.querySelector("form");
  form.elements.theme.value = chosen.theme === "light" ? "light" : "dark";
  form.elements.favorite.value = getVenue(chosen.favorite).id;
  for (const input of form.querySelectorAll('[name="alert"]')) input.checked = Boolean(chosen.alerts[input.value]);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = new FormData(form);
    const theme = values.get("theme");
    const favorite = values.get("favorite");
    const saved = writeLocal("preferences", { theme, favorite, alerts: Object.fromEntries(alertTypes.map(([id]) => [id, values.getAll("alert").includes(id)])) });
    if (saved) {
      document.documentElement.dataset.theme = theme;
      context.select(favorite);
    }
    target.querySelector("[data-settings-result]").innerHTML = saved ? notice("Settings saved", "Your preferences are set on this device.")
      : notice("Settings could not be saved", "Check whether this browser allows local storage.", { error: true });
  });
}
