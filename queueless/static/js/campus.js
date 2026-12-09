import { api } from "./api.js";
import { disposeCharts, forecastGraph, sparkline } from "./charts.js";
import { planner } from "./planner.js";
import {
  VENUES, apiTime, atCampus, badge, crowd, dated, day, demoTime, duration, escape, failure, field, floorSlot,
  getVenue, icon, link, loading, locationField, notice, page, pairs, panelHead, percent, shift, tile, time,
} from "./ui.js";

function forecastRange(demo) {
  const start = floorSlot(demo ? demoTime : Date.now());
  return [apiTime(start), apiTime(shift(start, 120))];
}

function mainSlot(data) {
  return data?.slots?.[0];
}

export function publicPreview(target) {
  target.innerHTML = `${panelHead("Campus forecast preview", "Next two hours · campus time (IST)", "chart")}
    <form class="form-grid">${locationField("college-mess")}<button class="button" type="submit">View Forecast</button></form>
    <div class="result" data-preview-output aria-live="polite"></div>`;
  const form = target.querySelector("form");
  const chart = target.querySelector("[data-preview-output]");
  let version = 0;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const current = ++version;
    chart.innerHTML = loading("Loading forecast");
    disposeCharts();
    try {
      const response = await api.forecast(form.elements.venue.value, ...forecastRange(false));
      if (current === version) forecastGraph(chart, response.slots, { compact: true });
    } catch (error) {
      if (current === version) chart.innerHTML = failure(error, "Forecast unavailable");
    }
  });
}

function slotWait(venue, slot) {
  if (venue.id === "library") return Number.isFinite(slot?.estimated_wait_minutes) ? `${duration(slot.estimated_wait_minutes)} seat delay` : "Seat delay unavailable";
  if (venue.id === "sports-block" && slot?.queue?.kind === "reservation_availability") return `${duration(slot.estimated_wait_minutes)} reservation delay`;
  return Number.isFinite(slot?.estimated_wait_minutes) ? `${duration(slot.estimated_wait_minutes)} wait` : "Wait unavailable";
}

const waitTitle = (id) => id === "library" ? "Seat availability delay" : id === "sports-block" ? "Reservation delay" : "Estimated queue wait";

const count = (value) => Number.isFinite(value) ? `${Math.round(value)} people` : "Unavailable";
const windowText = (window) => window ? `${time(window.starts_at)}–${time(window.ends_at)} · ${duration(window.duration_minutes)}` : "Unavailable";

function summary(id, current, data, item, quiet) {
  const venue = getVenue(id);
  const capacity = item?.capacity;
  const details = current?.explanation;
  return pairs([
    ["Status", crowd(current)[0]],
    ["Estimated occupancy", percent(current?.occupancy_pct)],
    [venue.id === "library" ? "Seat availability delay" : venue.id === "sports-block" ? "Reservation delay" : "Estimated wait", duration(current?.estimated_wait_minutes)],
    ["Facility capacity", capacity ? `${capacity} people` : "Unconfigured"],
    [venue.purpose, "Use planner"],
    ["Quiet window", windowText(quiet?.[0])],
    ["Data coverage", details?.data_coverage ?? (data?.slots?.length ? `${data.slots.filter((slot) => Number.isFinite(slot.occupancy_pct)).length} forecast slots` : "Unavailable")],
    ["Latest observation", details?.latest_observation_at ? dated(details.latest_observation_at) : "Unavailable"],
  ]);
}

function facilityFacts(venue, item, current, windows) {
  const queue = current?.queue;
  const seats = queue?.seats_available;
  const windowsText = windowText(windows?.[0]);
  switch (venue.id) {
    case "library": return [["Available seats", Number.isFinite(seats) ? String(seats) : "Unavailable"], ["Upcoming quiet period", windowsText]];
    case "sports-block": return [
      ["Available reservation places", Number.isFinite(queue?.units_available) ? String(queue.units_available) : "Unavailable"],
      ["Playing duration", duration(current?.default_visit_minutes)], ["Activities & reserved capacity", "See Sports Booking"],
    ];
    default: return [
      [venue.id === "college-mess" ? "Serving queue" : "Ordering queue", count(queue?.queue_people)],
      ["Preparation time", duration(queue?.preparation_minutes)],
      ["Estimated seating", Number.isFinite(seats) ? String(seats) : "Unavailable"],
      ["Typical visit duration", duration(item?.default_total_visit_minutes)],
      ["Expected finish if arriving now", item?.default_finish_at ? time(item.default_finish_at) : "Unavailable"],
    ];
  }
}

export function dashboard(target, context) {
  let selected = context.venue;
  let chosenArrival = null;
  let data = new Map();
  let catalog = new Map();
  let campus;
  let dashboardError;
  const quietByVenue = new Map();
  let loadVersion = 0;
  const range = forecastRange(context.demo);

  target.innerHTML = `${page("Campus Overview", "Plan your next stop around the crowd and the time you have.",
    `<span class="pill ${context.demo ? "accent" : ""}" data-simulation-mode><span class="status-dot"></span>${context.demo ? "Guided demo" : "Campus mode"}</span>
    <span class="clock mobile-campus-clock" data-campus-time>${time(context.demo ? demoTime : Date.now())} IST</span>
    <button class="button button-small" type="button" data-refresh>${icon("signal")} Refresh</button>`)}
    <dl class="metrics" data-summary aria-label="Campus overview"></dl>
    <div class="dashboard-grid">
      <section class="stack">
        <div><div class="section-title"><h2>Campus facilities</h2><span class="pill">5 locations</span></div>
        <div class="facility-list">${VENUES.map((venue) => `<button class="facility-card" data-venue="${venue.id}" type="button" aria-pressed="${venue.id === selected}">
          ${tile(venue.icon)}<span><strong>${venue.name}</strong><small data-card-info>${venue.type}</small></span><span data-card-spark></span>
        </button>`).join("")}</div></div>
        <section class="panel facility-panel" aria-label="Selected facility details" data-details></section>
      </section>
      <div class="stack dashboard-middle">
        <section class="panel panel-pad" data-center aria-label="Selected facility forecast"></section>
        <section class="panel panel-pad">
          ${panelHead("Campus schematic", "Facility connections are illustrative.", "pin")}
          <div class="map" aria-label="Schematic campus facilities">
            <svg viewBox="0 0 300 140" preserveAspectRatio="none" class="map-paths" aria-hidden="true"><path d="M25 42H255M140 42V105H250"/></svg>
            ${VENUES.map((venue) => `<button type="button" data-venue="${venue.id}" aria-pressed="${venue.id === selected}">${icon(venue.icon)}<span>${venue.name}</span><span class="status-dot tone-unknown" data-map-status aria-label="Status unavailable" role="img"></span></button>`).join("")}
          </div>
        </section>
      </div>
      <section class="panel panel-pad dashboard-planner" data-planner aria-label="Visit planner"></section>
    </div>`;

  const plannerUI = planner(target.querySelector("[data-planner]"), {
    venue: selected,
    demo: context.demo,
    onVenue: (id) => select(id),
    onRecommendation: (arrival) => {
      chosenArrival = arrival;
      renderCenter();
    },
  });

  const currentFor = (id) => (context.demo ? null : catalog.get(id)?.current) ?? mainSlot(data.get(id));

  function renderSummary() {
    const slots = VENUES.map(({ id }) => currentFor(id)).filter((slot) => Number.isFinite(slot?.occupancy_pct));
    const highs = [...data].flatMap(([id, times]) => {
      const high = times.slots?.slice(1).find((slot) => crowd(slot)[1] === "high");
      return high ? [{ id, stamp: high.starts_at }] : [];
    }).sort((a, b) => Date.parse(a.stamp) - Date.parse(b.stamp));
    const alert = highs[0];
    const calmer = VENUES.flatMap(({ id }) => {
      const window = quietByVenue.get(id)?.[0];
      return window ? [{ id, stamp: window.starts_at }] : [];
    }).sort((a, b) => Date.parse(a.stamp) - Date.parse(b.stamp))[0];
    const freshest = slots.map((slot) => slot.explanation?.latest_observation_at).filter(Boolean).sort().at(-1);
    const mode = target.querySelector("[data-simulation-mode]");
    const simulated = campus?.demo || slots.some((slot) => slot.explanation?.simulated);
    mode.classList.toggle("accent", Boolean(context.demo || simulated));
    mode.innerHTML = `<span class="status-dot"></span>${simulated ? "Simulated data" : context.demo ? "Guided demo" : "Campus mode"}`;
    target.querySelector("[data-summary]").innerHTML = [
      ["Coverage now", slots.length ? `${slots.length} of 5 facilities` : "Unavailable", "signal"],
      ["Next high-crowd alert", alert ? `${getVenue(alert.id).name} · ${time(alert.stamp)}` : slots.length ? "None in this range" : "Unavailable", "up"],
      ["Next quiet window", calmer ? `${getVenue(calmer.id).name} · ${time(calmer.stamp)}` : "Unavailable", "route"],
      ["Latest observation", freshest ? `${dated(freshest)} IST` : "Unavailable", "clock"],
    ].map(([label, value, symbol]) => `<div class="panel metric"><dt>${icon(symbol)} ${label}</dt><dd>${escape(value)}</dd></div>`).join("");
  }

  function renderCards() {
    for (const button of target.querySelectorAll("[data-venue]")) {
      const id = button.dataset.venue;
      button.setAttribute("aria-pressed", String(id === selected));
      const venue = getVenue(id);
      const slots = data.get(id);
      const slot = currentFor(id);
      const [label, tone] = crowd(slot);
      const info = button.querySelector("[data-card-info]");
      if (info) {
        const metrics = Number.isFinite(slot?.occupancy_pct) ? `${percent(slot.occupancy_pct)} · ${slotWait(venue, slot)}` : slotWait(venue, slot);
        const quiet = quietByVenue.get(id)?.[0];
        info.innerHTML = `<span class="tone-${tone}">${label}</span> · ${metrics}${quiet ? `<br>Quiet from ${time(quiet.starts_at)} · ${duration(quiet.duration_minutes)}` : ""}`;
        button.querySelector("[data-card-spark]").innerHTML = sparkline(slots?.slots?.slice(0, 8));
      }
      const dot = button.querySelector("[data-map-status]");
      if (dot) {
        dot.className = `status-dot tone-${tone}`;
        dot.setAttribute("aria-label", label);
        button.setAttribute("aria-label", `${venue.name}: ${label}`);
      }
    }

    const venue = getVenue(selected);
    const current = data.get(selected);
    const details = target.querySelector("[data-details]");
    details.innerHTML = `<div class="section-title"><h2>${venue.name}</h2>${badge(currentFor(selected))}</div>
      ${summary(selected, currentFor(selected), current, catalog.get(selected), quietByVenue.get(selected))}
      ${dashboardError && !catalog.size ? failure(dashboardError, "Venue data unavailable", "dashboard") : ""}
      <div class="actions">${link(`locations/${selected}`, "Location details", "pin")}</div>`;
  }

  function renderCenter() {
    const center = target.querySelector("[data-center]");
    const venue = getVenue(selected);
    const current = data.get(selected);
    center.innerHTML = `<div class="panel-head"><div><div class="eyebrow accent">${icon(venue.icon)} Location analytics</div><h2>${venue.name} forecast</h2><p>Next two hours · 15-minute estimates · IST</p></div>${badge(currentFor(selected))}</div>
      <div data-overview-chart></div><div class="actions chart-actions">
        ${link(`forecast/${selected}`, "View Forecast", "chart")}
        ${link(`planner/${selected}`, "Plan Visit", "route")}
        ${link(`check-ins/${selected}`, "Quick Check-in", "users")}
      </div>`;
    disposeCharts();
    const chart = center.querySelector("[data-overview-chart]");
    if (current) {
      forecastGraph(chart, current.slots, { compact: true, recommendation: chosenArrival, waitLabel: waitTitle(selected) });
    } else {
      const message = forecastErrors.get(selected);
      chart.innerHTML = `<div class="chart-blank">${message ? failure(message, "Forecast unavailable", "dashboard") : loading("Forecast loading")}</div>`;
    }
  }

  function select(id) {
    if (selected !== id) chosenArrival = null;
    selected = id;
    context.select(id);
    plannerUI.setVenue(id);
    renderCards();
    renderCenter();
  }

  let forecastErrors = new Map();
  function refresh() {
    const version = ++loadVersion;
    data = new Map();
    forecastErrors = new Map();
    catalog = new Map();
    quietByVenue.clear();
    dashboardError = undefined;
    renderSummary();
    renderCards();
    renderCenter();

    api.dashboard().then((response) => {
      if (!target.isConnected || version !== loadVersion) return;
      campus = response;
      catalog = new Map(response.venues.map((venue) => [venue.id, venue]));
      if (!context.demo) for (const venue of response.venues) quietByVenue.set(venue.id, venue.quiet_windows);
      renderSummary();
      renderCards();
    }).catch(() => {
      api.venues().then(({ venues }) => {
        if (!target.isConnected || version !== loadVersion) return;
        catalog = new Map(venues.map((venue) => [venue.id, venue]));
        renderCards();
      }).catch((error) => {
        if (!target.isConnected || version !== loadVersion) return;
        dashboardError = error;
        renderCards();
      });
    });

    for (const venue of VENUES) {
      api.forecast(venue.id, ...range).then((response) => {
        if (!target.isConnected || version !== loadVersion) return;
        data.set(venue.id, response);
        renderSummary();
        renderCards();
        if (selected === venue.id) renderCenter();
      }).catch((error) => {
        if (!target.isConnected || version !== loadVersion) return;
        forecastErrors.set(venue.id, error);
        if (selected === venue.id) renderCenter();
      });
      if (context.demo) api.quiet(venue.id, ...range).then(({ windows }) => {
        if (!target.isConnected || version !== loadVersion) return;
        quietByVenue.set(venue.id, windows);
        renderSummary();
        renderCards();
      }).catch(() => {});
    }
  }

  target.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (button?.dataset.venue) select(button.dataset.venue);
    if (button?.hasAttribute("data-refresh") || button?.dataset.retry === "dashboard") {
      api.refresh();
      refresh();
    }
  });
  refresh();
}

export function locationPage(target, context) {
  const venue = getVenue(context.venue);
  target.innerHTML = `${page(venue.name, venue.id === "library"
    ? "Use occupancy to plan a study visit. Seat availability and any queue are separate estimates."
    : `Explore campus forecasts and plan your next ${venue.type.toLowerCase()} visit.`,
  link(`planner/${venue.id}`, "Plan Visit", "route", true) + link(`check-ins/${venue.id}`, "Quick Check-in", "users"))}
  <div class="actions location-links" aria-label="Choose a campus location">${VENUES.map((item) => link(`locations/${item.id}`, item.name, item.icon, item.id === venue.id)).join("")}</div>
  <div class="split">
    <section class="panel panel-pad">${panelHead("Location forecast", "Next two hours · campus time (IST)", "chart")}<div data-location-chart></div></section>
    <div class="stack">
      <section class="panel panel-pad">${panelHead("Visit information", venue.type, venue.icon)}<div data-location-details></div></section>
      <section class="panel panel-pad">${panelHead(venue.purpose, "Find an open time that works with your schedule.", "route")}
        <div class="actions">${link(`planner/${venue.id}`, "Open Planner", "route", true)}${venue.id === "sports-block" ? link("booking", "Demo Booking", "calendar") : ""}</div>
      </section>
    </div>
  </div>`;
  const chart = target.querySelector("[data-location-chart]");
  const details = target.querySelector("[data-location-details]");
  async function load() {
    chart.innerHTML = loading("Loading forecast");
    details.innerHTML = loading("Loading venue details");
    const range = forecastRange(context.demo);
    const [forecast, catalog, windows] = await Promise.allSettled([
      api.forecast(venue.id, ...range),
      api.dashboard().catch(() => api.venues()),
      api.quiet(venue.id, ...range),
    ]);
    if (!target.isConnected) return;
    const data = forecast.status === "fulfilled" ? forecast.value : undefined;
    const meta = catalog.status === "fulfilled" ? catalog.value.venues.find((item) => item.id === venue.id) : undefined;
    const current = (context.demo ? null : meta?.current) ?? mainSlot(data);
    const quiet = windows.value?.windows ?? meta?.quiet_windows;
    const extra = pairs(facilityFacts(venue, context.demo ? null : meta, current, quiet));
    details.innerHTML = summary(venue.id, current, data, meta, quiet) + extra;
    if (catalog.status === "rejected") details.insertAdjacentHTML("beforeend", failure(catalog.reason, "Venue catalog unavailable", "location"));
    disposeCharts();
    if (data) forecastGraph(chart, data.slots, { waitLabel: waitTitle(venue.id) });
    else chart.innerHTML = failure(forecast.reason, "Location forecast unavailable", "location");
  }
  target.addEventListener("click", (event) => {
    if (event.target.closest('[data-retry="location"]')) {
      api.refresh();
      load();
    }
  });
  load();
}

export function forecastPage(target, context) {
  const start = context.demo ? demoTime : Date.now();
  target.innerHTML = `${page("Crowd Forecast", "Explore occupancy and wait estimates by time and location.")}
    <section class="panel panel-pad">
      <form class="forecast-form form-grid">
        ${locationField(context.venue)}
        ${field("Date (IST)", `<input type="date" name="date" required value="${day(start)}">`)}
        ${field("Forecast range", '<select name="range"><option value="2">Next two hours</option><option value="6">Six hours from noon</option><option value="24">Whole day</option></select>')}
        ${field("Chart metric", '<select name="metric"><option value="occupancy">Occupancy</option><option value="wait">Estimated wait</option></select>')}
        <button type="submit" class="button button-primary">${icon("chart")} Load Forecast</button>
      </form>
      <div class="forecast-visual" data-forecast-chart aria-live="polite"></div>
      <div class="forecast-visual" data-forecast-windows aria-live="polite"></div>
    </section>
    <section class="panel panel-pad weekly">
      ${panelHead("Weekly forecast heatmap", "Compare afternoon forecast occupancy across seven days starting on the selected date.", "grid")}
      <button class="button button-small" data-week type="button">${icon("calendar")} Load Weekly Forecast</button>
      <div class="result" data-heatmap aria-live="polite"></div>
    </section>`;
  const form = target.querySelector("form");
  const chart = target.querySelector("[data-forecast-chart]");
  const windowPanel = target.querySelector("[data-forecast-windows]");
  const week = target.querySelector("[data-heatmap]");
  const weekButton = target.querySelector("[data-week]");
  let version = 0;
  let weekVersion = 0;

  async function load() {
    if (!form.reportValidity()) return;
    const current = ++version;
    const { venue, date, range, metric } = Object.fromEntries(new FormData(form));
    context.select(venue);
    const hours = Number(range);
    const from = hours === 2 && date === day(start) ? floorSlot(start) : atCampus(`${date}T${hours === 24 ? "00:00" : "12:00"}`);
    const interval = [apiTime(from), apiTime(shift(from, hours * 60))];
    const waitLabel = waitTitle(venue);
    chart.innerHTML = loading("Loading forecast");
    windowPanel.replaceChildren();
    disposeCharts();
    try {
      const data = await api.forecast(venue, ...interval);
      if (!target.isConnected || version !== current) return;
      forecastGraph(chart, data.slots, { wait: metric === "wait", signals: true, waitLabel });
      const peak = data.slots.filter((slot) => Number.isFinite(slot.occupancy_pct)).reduce((best, slot) =>
        !best || best.occupancy_pct < slot.occupancy_pct ? slot : best, undefined);
      let quiet;
      try { quiet = (await api.quiet(venue, ...interval)).windows; } catch { /* The forecast remains available on its own. */ }
      if (target.isConnected && version === current) windowPanel.innerHTML = pairs([
        ["Peak in this range", peak ? `${time(peak.starts_at)} · ${percent(peak.occupancy_pct)}` : "Unavailable"],
        ["First quiet window", quiet?.length ? windowText(quiet[0]) : quiet ? "None in range" : "Unavailable"],
      ]);
    } catch (error) {
      if (target.isConnected && version === current) chart.innerHTML = failure(error, "Forecast unavailable", "forecast");
    }
  }

  async function loadWeek() {
    if (!form.reportValidity()) return;
    const current = ++weekVersion;
    const { venue, date } = Object.fromEntries(new FormData(form));
    const noon = atCampus(`${date}T12:00`);
    week.innerHTML = loading("Loading weekly forecasts");
    weekButton.disabled = true;
    const days = Array.from({ length: 7 }, (_, index) => shift(noon, index * 1_440));
    const results = await Promise.allSettled(days.map((dateTime) =>
      api.forecast(venue, apiTime(dateTime), apiTime(shift(dateTime, 180)))));
    if (!target.isConnected || weekVersion !== current) return;
    weekButton.disabled = false;
    if (results.every((result) => result.status === "rejected")) {
      week.innerHTML = failure(results[0].reason, "Weekly forecast unavailable", "week");
      return;
    }
    const weekday = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", weekday: "short", day: "numeric" });
    const rows = results.map((result, index) => {
      const byTime = new Map(result.value?.slots?.map((slot) => [Date.parse(slot.starts_at), slot]));
      const cells = Array.from({ length: 12 }, (_, slotIndex) => {
        const slot = byTime.get(+shift(days[index], 15 * slotIndex));
        return `<td class="heat-cell tone-${crowd(slot)[1]}">${Number.isFinite(slot?.occupancy_pct) ? percent(slot.occupancy_pct) : "—"}</td>`;
      });
      return `<tr><th scope="row">${weekday.format(days[index])}</th>${cells.join("")}</tr>`;
    });
    week.innerHTML = `<div class="table-wrap" tabindex="0" role="region" aria-label="Weekly occupancy table"><table><thead><tr><th scope="col">Date</th>
      ${Array.from({ length: 12 }, (_, index) => `<th scope="col">${time(shift(noon, index * 15))}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div><p class="small">Dashes indicate unavailable estimates.</p>`;
  }

  form.addEventListener("submit", (event) => { event.preventDefault(); load(); });
  form.addEventListener("input", () => {
    ++weekVersion;
    weekButton.disabled = false;
    week.replaceChildren();
    load();
  });
  target.addEventListener("click", (event) => {
    if (event.target.closest("[data-week], [data-retry=week]")) loadWeek();
    if (event.target.closest("[data-retry=forecast]")) load();
  });
  load();
}
