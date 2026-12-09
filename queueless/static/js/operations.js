import { api } from "./api.js";
import { comparisonGraph, disposeCharts, optimizationGraph } from "./charts.js";
import {
  apiTime, atCampus, campusInput, dated, day, demoTime, duration, escape, failure, field, floorSlot,
  getVenue, icon, loading, locationField, notice, numberField, page, pairs, panelHead, percent,
  readLocal, shift, time, writeLocal,
} from "./ui.js";

const reportLevels = [
  ["very_quiet", "Very quiet"], ["quiet", "Quiet"], ["moderate", "Moderate"], ["busy", "Busy"],
  ["extremely_crowded", "Extremely crowded"],
];
const reportLabel = (id) => reportLevels.find(([value]) => value === id)?.[1] ?? id;

export function checkIns(target, context) {
  target.innerHTML = `${page("Community Check-ins", "Share a crowd estimate to help the next person plan their visit.")}
    <div class="split">
      <section class="panel panel-pad">${panelHead("Quick check-in", "Anonymous campus feedback", "users")}
        <form class="form-grid" data-check-in>
          ${locationField(context.venue, true)}
          <fieldset class="full"><legend>How crowded is it?</legend><div class="selection-row">${reportLevels.map(([id, label]) =>
            `<label class="radio-card"><input type="radio" name="level" value="${id}" required> ${label}</label>`).join("")}</div></fieldset>
          ${numberField("Queue length (optional)", "queue_length", "", 0, 10_000)}
          ${numberField("Estimated wait in min (optional)", "estimated_wait_minutes", "", 0, 240)}
          ${numberField("Seats available (optional)", "seats_available", "", 0, 10_000)}
          <p class="small full">At the Library, report seats or seat availability delay.</p>
          <button class="button button-primary full" type="submit">${icon("check")} Submit Check-in</button>
        </form>
        <div class="result" data-check-result aria-live="polite"></div>
      </section>
      <div class="stack">
        <section class="panel panel-pad" data-my-reports></section>
        <section class="panel panel-pad">${panelHead("Recent anonymous reports", "", "users")}
          <div data-community-feed aria-live="polite"></div></section>
      </div>
    </div>`;
  const form = target.querySelector("form");
  const result = target.querySelector("[data-check-result]");
  const reportsPanel = target.querySelector("[data-my-reports]");
  const feed = target.querySelector("[data-community-feed]");
  let reporter;
  let feedRequest = 0;

  async function refreshFeed() {
    const currentRequest = ++feedRequest;
    feed.innerHTML = loading("Loading anonymous reports");
    try {
      const data = await api.community(form.elements.venue.value);
      if (!target.isConnected || currentRequest !== feedRequest) return;
      feed.innerHTML = data.reports.length ? `<ul class="empty-list">${data.reports.map((entry) =>
        `<li class="notice"><strong>${escape(reportLabel(entry.crowd_level))}</strong><p>${dated(entry.starts_at)} · ${escape(entry.report_count)} report(s) in this 15-minute slot</p></li>`).join("")}</ul>`
        : notice("No recent reports", "Accepted reports from the past 24 hours appear in 15-minute groups.");
    } catch (error) {
      if (target.isConnected && currentRequest === feedRequest) feed.innerHTML = failure(error, "Community feed unavailable");
    }
  }

  function refreshReporter() {
    api.reporter().then((response) => {
      if (!target.isConnected) return;
      reporter = response;
      reports();
    }).catch(() => {});
  }

  function reports() {
    const entries = readLocal("reports", []);
    const list = Array.isArray(entries) ? entries : [];
    reportsPanel.innerHTML = `${panelHead("Your contributions", "Receipts on this device", "shield")}
      ${pairs([["Reporter reliability", Number.isFinite(reporter?.reliability) ? percent(100 * reporter.reliability) : "Unavailable"],
        ["Verified reports", reporter?.verified_reports ?? "Unavailable"]])}
      <p class="small">Reliability starts at 50%. Independently verified aggregate counts update it according to how closely your reports match those counts.</p>
      <div class="result">${list.length ? `<ul class="empty-list">${list.map((entry) => `<li class="notice"><strong>${getVenue(entry.venue_id).name}</strong><p>${escape(reportLabel(entry.crowd_level))} · ${dated(entry.reported_at)}</p></li>`).join("")}</ul>`
        : notice("No receipts yet", "Accepted reports will appear here.")}</div>`;
  }
  reports();
  refreshReporter();

  function select() {
    const id = form.elements.venue.value;
    context.select(id);
    form.elements.queue_length.disabled = id === "library";
    refreshFeed();
  }
  form.elements.venue.addEventListener("change", select);
  select();
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(form);
    const level = values.get("level");
    if (!level) return;
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    result.innerHTML = loading("Submitting your check-in");
    try {
      const optional = ["queue_length", "estimated_wait_minutes", "seats_available"].filter((key) => values.get(key));
      const entry = await api.checkIn(values.get("venue"), {
        crowd_level: level,
        ...Object.fromEntries(optional.map((key) => [key, Number(values.get(key))])),
      });
      const existing = readLocal("reports", []);
      const list = Array.isArray(existing) ? existing : [];
      if (!context.demo) writeLocal("reports", [entry, ...list.filter((report) => report.id !== entry.id)].slice(0, 20));
      if (!target.isConnected) return;
      result.innerHTML = notice("Check-in received", `${getVenue(entry.venue_id).name} · ${reportLabel(entry.crowd_level)} · ${dated(entry.reported_at)}`);
      form.querySelector("input:checked").checked = false;
      reports();
      refreshReporter();
      refreshFeed();
      api.refresh();
    } catch (error) {
      if (target.isConnected) result.innerHTML = failure(error, "Check-in could not be submitted");
    } finally {
      button.disabled = false;
    }
  });
}

const presentationEvents = {
  early_lecture_release: ["12:20", 25, 8],
  club_event: ["13:15", 15, 28],
  canteen_closure: ["13:00", 60, 96],
};

const scenarios = [
  ["early_lecture_release", "Lecture ends early", 6],
  ["late_lecture_release", "Lecture ends late", 6],
  ["club_event", "Club event", 10],
  ["canteen_closure", "Canteen closure", 0, "canteen"],
  ["brew_bakes_closure", "Brew Bakes closure", 0, "brew-bakes"],
  ["sports_tournament", "Sports tournament", 12, "sports-block"],
  ["library_exam_demand", "Examination rush", 15, "library"],
  ["additional_serving_counters", "Additional mess counter", 0, "college-mess", 3],
  ["reduced_service_capacity", "Reduced service capacity", 0, "", 1],
];

export function simulator(target, context) {
  const start = context.demo ? atCampus(`2026-12-09T${presentationEvents.club_event[0]}`) : floorSlot(Date.now());
  target.innerHTML = `${page("What-if Simulator", "Explore how a hypothetical event could change the forecast. Scenarios do not change the baseline.")}
    <div class="split">
      <section class="panel panel-pad">${panelHead("Scenario controls", "Enter hypothetical demand and operating conditions.", "flask")}
        <form class="form-grid">
          ${field("Scenario", `<select name="scenario">${scenarios.map(([id, name]) => `<option value="${id}"${id === (context.demo ? "club_event" : "early_lecture_release") ? " selected" : ""}>${name}</option>`).join("")}</select>`, true)}
          ${locationField(context.venue, true)}
          ${field("Event start (IST)", `<input type="datetime-local" name="start" value="${campusInput(start)}" required>`, true)}
          ${numberField("Event duration (min)", "duration", context.demo ? 15 : 30, 1, 180)}
          ${numberField("Additional visitors per slot", "visitors", context.demo ? presentationEvents.club_event[2] : 6, 0, 10_000)}
          ${numberField("Event severity (%)", "severity", 100, 0, 100)}
          ${numberField("Occupancy change (pp)", "delta", 0, -100, 100)}
          ${field("Service rate per minute (optional)", '<input type="number" name="rate" min="0.001" max="100000" step="any">')}
          ${numberField("Facility capacity (optional)", "capacity", "", 1, 100_000)}
          <p class="small full" data-scenario-note></p>
          <div class="actions full"><button type="submit" class="button button-primary">${icon("flask")} Run Simulation</button><button class="button" type="reset">Reset</button></div>
        </form>
      </section>
      <section class="panel panel-pad">${panelHead("Original vs. adjusted", "Deterministic scenario comparison from Flask", "chart")}
        <div class="selection-row" role="group" aria-label="Simulation chart metric">
          <button class="button button-small" type="button" data-sim-metric="occupancy" aria-pressed="true">Occupancy</button>
          <button class="button button-small" type="button" data-sim-metric="wait" aria-pressed="false">Wait</button>
        </div>
        <div class="result" data-simulation-result aria-live="polite"></div>
      </section>
    </div>`;
  const form = target.querySelector("form");
  const output = target.querySelector("[data-simulation-result]");
  const note = form.querySelector("[data-scenario-note]");
  const submit = form.querySelector('button[type="submit"]');
  let result;
  let metric = "occupancy";
  let request;

  function describe(choose) {
    const [id, , visitors, facility, rate] = scenarios.find(([key]) => key === form.elements.scenario.value);
    const closed = id.endsWith("_closure");
    const preset = context.demo && presentationEvents[id];
    const diversion = preset && id === "canteen_closure";
    if (choose) {
      form.elements.visitors.value = preset ? preset[2] : visitors;
      form.elements.rate.value = rate ?? "";
      if (preset) {
        form.elements.start.value = `2026-12-09T${preset[0]}`;
        form.elements.duration.value = preset[1];
        form.elements.venue.value = "college-mess";
      } else if (facility) form.elements.venue.value = facility;
    }
    form.elements.venue.disabled = closed || Boolean(preset);
    form.elements.delta.disabled = closed;
    form.elements.visitors.disabled = closed && !diversion;
    submit.disabled = false;
    note.textContent = diversion ? "75% of the synthetic canteen visitors divert to the College Mess."
      : preset && id === "club_event" ? "One seventh of the first slot’s extra visitors return in the following slot."
      : closed ? `${getVenue(facility).name} will close for the event window.`
      : "The service compares a 20-minute visit within the simulated time range.";
  }

  function discard() {
    request?.abort();
    result = undefined;
    output.innerHTML = notice("Choose a scenario", "Run it to compare forecasts and estimated waits.");
    disposeCharts();
  }

  function render() {
    if (!result) return;
    output.innerHTML = `<div data-comparison></div><div class="result">
      ${pairs([
        ["Original event-slot occupancy", percent(result.baseline.occupancy_pct)],
        ["Adjusted event-slot occupancy", percent(result.adjusted.occupancy_pct)],
        ["Original event-slot wait", duration(result.baseline.estimated_wait_minutes)],
        ["Adjusted event-slot wait", duration(result.adjusted.estimated_wait_minutes)],
        ["Original recommended arrival", time(result.response.baseline_recommendation?.arrival_at)],
        ["Adjusted recommended arrival", time(result.response.simulated_recommendation?.arrival_at)],
        ["Original recommended wait", duration(result.response.baseline_recommendation?.estimated_wait_minutes)],
        ["Adjusted recommended wait", duration(result.response.simulated_recommendation?.estimated_wait_minutes)],
        ["Expected completion", time(result.response.expected_completion_at)],
        ["Arrival change", duration(result.response.explanation?.arrival_change_minutes)],
      ])}
      <p class="small">${escape(result.response.explanation?.rules ?? (result.closed ? "This scenario closes the selected facility." : `Scenario input: ${result.delta} percentage points during the event window.`))}</p></div>`;
    disposeCharts();
    comparisonGraph(output.querySelector("[data-comparison]"), result.response.baseline_slots, result.response.simulated_slots, metric === "wait");
  }

  form.elements.scenario.addEventListener("change", () => describe(true));
  form.addEventListener("input", () => { discard(); describe(false); });
  form.addEventListener("reset", () => {
    discard();
    queueMicrotask(() => describe(false));
  });
  target.addEventListener("click", (event) => {
    const button = event.target.closest("[data-sim-metric]");
    if (!button) return;
    metric = button.dataset.simMetric;
    for (const option of target.querySelectorAll("[data-sim-metric]")) option.setAttribute("aria-pressed", String(option === button));
    render();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    discard();
    const values = new FormData(form);
    const eventStart = atCampus(values.get("start"));
    const eventEnd = shift(eventStart, Number(values.get("duration")));
    const kind = values.get("scenario");
    const preset = context.demo && presentationEvents[kind];
    const before = preset ? atCampus("2026-12-09T12:30") : shift(floorSlot(eventStart), -45);
    const after = preset ? atCampus("2026-12-09T14:00") : shift(floorSlot(eventEnd), 45);
    const closed = kind.endsWith("_closure");
    const diversion = preset && kind === "canteen_closure";
    const delta = closed ? 0 : Number(values.get("delta"));
    const venue = form.elements.venue.value;
    if ((kind === "additional_serving_counters" || kind === "reduced_service_capacity") && !values.get("rate") && !values.get("capacity")) {
      output.innerHTML = notice("Enter a rate or capacity", "Service scenarios need at least one operating override.", { error: true });
      return;
    }
    const adjustment = {
      kind, affected_venue_id: diversion ? "canteen" : venue,
      starts_at: apiTime(eventStart), ends_at: apiTime(eventEnd),
      occupancy_delta_pp: delta, is_closed: closed,
      additional_visitors: closed && !diversion ? 0 : Number(values.get("visitors")),
      severity: Number(values.get("severity")) / 100,
      ...(diversion ? { redistribute_to: venue, redistribution_fraction: 0.75 } : {}),
      ...(values.get("rate") ? { service_rate_per_minute: Number(values.get("rate")) } : {}),
      ...(values.get("capacity") ? { capacity: Number(values.get("capacity")) } : {}),
    };
    const adjustments = [adjustment];
    if (preset && kind === "club_event") {
      adjustments.push({ ...adjustment, starts_at: apiTime(eventEnd), ends_at: apiTime(shift(eventEnd, 15)),
        additional_visitors: Math.round(adjustment.additional_visitors / 7) });
    }
    const controller = new AbortController();
    request = controller;
    submit.disabled = true;
    output.innerHTML = loading("Running the simulation");
    try {
      const response = await api.simulate({
        venue_id: venue,
        start: apiTime(before),
        end: apiTime(after),
        visit: { earliest_arrival: apiTime(before), finish_by: apiTime(after), visit_minutes: 20 },
        adjustments,
      }, AbortSignal.any([controller.signal, AbortSignal.timeout(12_000)]));
      if (!target.isConnected || controller.signal.aborted) return;
      const during = (slot) => +shift(slot.starts_at, 15) > +eventStart && Date.parse(slot.starts_at) < +eventEnd;
      result = {
        response, delta, closed,
        baseline: response.baseline_slots.find(during) ?? {},
        adjusted: response.simulated_slots.find(during) ?? {},
      };
      render();
    } catch (error) {
      if (target.isConnected && !controller.signal.aborted) output.innerHTML = failure(error, "Simulation unavailable");
    } finally {
      if (request === controller) submit.disabled = false;
    }
  });
  describe(false);
  discard();
}

export function optimization(target) {
  const illustration = [20, 40, 80, 55, 30, 15];
  target.innerHTML = `${page("Crowd Optimization", "See how flexible arrival times could spread the same visits across quieter slots.",
    '<span class="pill accent">Presentation illustration</span>')}
    <div class="metrics" aria-label="Illustrative optimization metrics">${[
      ["Total visits", "240"], ["Original peak", "80"], ["Illustrative peak", "50"], ["Simulated peak reduction", "37.5%"],
    ].map(([label, value]) => `<dl class="panel metric"><dt>${label}</dt><dd>${value}</dd></dl>`).join("")}</div>
    <div class="split">
      <section class="panel panel-pad">${panelHead("Before and after", "Six 20-minute slots · presentation example", "chart")}<div data-optimization-chart></div></section>
      <div class="stack">
        <section class="panel panel-pad">${panelHead("40 redistributed visits", "Each strand represents 10 illustrative visits.", "shuffle")}
          <svg class="redistribution" viewBox="0 0 300 90" preserveAspectRatio="none" role="img" aria-label="Four strands show forty redistributed visits.">
            <path d="M0 38C125 38 170 14 300 14" stroke="var(--blue)"/><path d="M0 45C125 45 170 32 300 32" stroke="var(--blue)"/>
            <path d="M0 52C125 52 170 60 300 60" stroke="var(--teal)"/><path d="M0 59C125 59 170 79 300 79" stroke="var(--teal)"/>
          </svg>
          <p class="small">The illustration models arrival redistribution. Campus impact has yet to be measured.</p>
        </section>
        <section class="panel panel-pad">${panelHead("Run a 15-minute scenario", "Use the illustration’s arrival counts as independent scenario inputs.", "settings")}
          <form class="form-grid">
            ${locationField("college-mess", true)}
            ${field('<span>Flexible visitors (<output data-flex>40</output>%)</span>', '<input name="flexible" type="range" min="0" max="100" value="40">', true)}
            ${numberField("Capacity (people)", "capacity", 100, 1, 100_000)}
            <button type="submit" class="button button-primary full">${icon("shuffle")} Run Optimization</button>
          </form>
        </section>
      </div>
    </div><section class="panel panel-pad result" data-optimization-result aria-live="polite"></section>`;
  optimizationGraph(target.querySelector("[data-optimization-chart]"), ["12:00 PM", "12:20 PM", "12:40 PM", "1:00 PM", "1:20 PM", "1:40 PM"],
    illustration, [30, 40, 50, 45, 40, 35]);
  const form = target.querySelector("form");
  const result = target.querySelector("[data-optimization-result]");
  let catalog = [];
  const cap = form.elements.capacity;
  function applyCapacity() {
    const configured = catalog.find((venue) => venue.id === form.elements.venue.value)?.capacity;
    cap.max = configured ?? 100_000;
    if (configured && Number(cap.value) > configured) cap.value = configured;
  }
  api.venues().then((response) => {
    catalog = response.venues;
    if (target.isConnected) applyCapacity();
  }).catch(() => {});
  form.elements.flexible.addEventListener("input", () => {
    form.querySelector("[data-flex]").value = form.elements.flexible.value;
  });
  form.elements.venue.addEventListener("change", applyCapacity);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = form.querySelector('button[type="submit"]');
    const selected = Object.fromEntries(new FormData(form));
    const from = atCampus(`${day()}T12:00`);
    const end = shift(from, 120);
    const visits = illustration.flatMap((count, bucket) => Array.from({ length: count }, (_, index) => {
      const flexible = index < Math.round(count * Number(selected.flexible) / 100);
      return {
        id: `visit-${bucket}-${index}`,
        original_arrival: apiTime(shift(from, bucket * 15)),
        visit_minutes: 15,
        ...(flexible ? { earliest_arrival: apiTime(from), finish_by: apiTime(end) } : {}),
      };
    }));
    submit.disabled = true;
    result.innerHTML = loading("Optimizing the scenario");
    disposeCharts();
    try {
      const data = await api.redistribute({
        venue_id: selected.venue, start: apiTime(from), end: apiTime(end), capacity: Number(selected.capacity), visits,
      });
      if (!target.isConnected) return;
      result.innerHTML = `${panelHead("Calculated scenario", `${getVenue(data.venue_id).name} · simulated results · 15-minute slots`, "shuffle")}
        ${pairs([["Total visits", data.total_visits], ["Original peak occupancy", data.original_peak],
          ["Optimized peak occupancy", data.optimized_peak], ["Redistributed visits", data.redistributed_visits],
          ["Peak reduction", percent(data.peak_reduction_pct)], ["Unassigned demand", data.unassigned_demand]])}
        <p>${escape(data.explanation)}</p><div class="result" data-calculated-chart></div>`;
      optimizationGraph(result.querySelector("[data-calculated-chart]"), data.slots.map(time), data.original_distribution, data.optimized_distribution, false);
    } catch (error) {
      if (target.isConnected) result.innerHTML = failure(error, "Optimization unavailable");
    } finally {
      submit.disabled = false;
    }
  });
}
