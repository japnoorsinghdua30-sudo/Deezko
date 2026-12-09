import { crowd, duration, escape, icon, notice, percent, time } from "./ui.js";

const active = new Map();
const color = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function disposeCharts() {
  for (const [canvas, chart] of active) {
    if (!canvas.isConnected) {
      chart.destroy();
      active.delete(canvas);
    }
  }
}

function graph(canvas, labels, sets, { max, unit = "", type = "line", select } = {}) {
  if (!canvas || !window.Chart) return false;
  let chart;
  try {
    const styles = {
      color: color("--muted"),
      font: { family: "Inter, system-ui", size: 11 },
    };
    chart = new window.Chart(canvas, {
      type,
      data: { labels, datasets: sets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: matchMedia("(prefers-reduced-motion: reduce)").matches ? false : { duration: 230 },
        interaction: { mode: "index", intersect: false },
        onClick: select ? (_, elements) => { if (elements.length) select(elements[0].index); } : undefined,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: ({ dataset, parsed }) => `${dataset.label}: ${parsed.y ?? "Unavailable"}${parsed.y === null ? "" : unit}` } },
        },
        scales: {
          x: { ticks: { ...styles, maxTicksLimit: 7, maxRotation: 0 }, grid: { display: false }, border: { color: color("--line") } },
          y: { min: 0, max, ticks: { ...styles, maxTicksLimit: 5, callback: (value) => `${value}${unit}` }, grid: { color: color("--line-soft") }, border: { display: false } },
        },
      },
    });
    active.set(canvas, chart);
    return true;
  } catch {
    window.Chart.getChart(canvas)?.destroy();
    return false;
  }
}

export function slotTable(slots, title = "Forecast data", selectable = true, signals = false, waitLabel = "Wait estimate") {
  return `<details class="chart-details" ${!window.Chart ? "open" : ""}><summary>${escape(title)}</summary>
  <div class="table-wrap" tabindex="0" role="region" aria-label="${escape(title)}"><table>
  <thead><tr><th scope="col">Campus time</th><th scope="col">Occupancy</th><th scope="col">${escape(waitLabel)}</th><th scope="col">Status</th>
    ${signals ? '<th scope="col">Historical baseline</th><th scope="col">Recent projection</th>' : ""}</tr></thead>
  <tbody>${slots.map((slot, index) => `<tr><th scope="row">${selectable ? `<button class="button button-small" data-slot="${index}" type="button">${time(slot.starts_at)}</button>` : time(slot.starts_at)}</th><td>${percent(slot.occupancy_pct)}</td><td>${duration(slot.estimated_wait_minutes)}</td><td>${crowd(slot)[0]}</td>
    ${signals ? `<td>${percent(slot.explanation?.historical_baseline_pct)}</td><td>${percent(slot.explanation?.recent_projection_pct)}</td>` : ""}</tr>`).join("")}</tbody>
  </table></div></details>`;
}

function chartError(target) {
  target.querySelector(".chart-stage").hidden = true;
  for (const table of target.querySelectorAll("details")) table.open = true;
}

export function forecastGraph(target, slots, { wait = false, compact = false, recommendation, signals = false, waitLabel = "Estimated wait" } = {}) {
  if (!slots?.length) {
    target.innerHTML = notice("No forecast slots", "Choose a different date or forecast range.");
    return;
  }
  const key = wait ? "estimated_wait_minutes" : "occupancy_pct";
  const label = wait ? waitLabel : "Forecast occupancy";
  const available = slots.some((slot) => Number.isFinite(slot[key]));
  const details = slotTable(slots, "View forecast data", true, signals, waitLabel);
  target.innerHTML = `${available ? `<div class="chart-stage${compact ? " compact" : ""}"><canvas role="img" aria-label="${label} by campus time. Data table follows."></canvas></div>` :
    notice("Estimates unavailable", "The service returned time slots without estimates for this view.")}
    ${signals && !wait ? '<div class="legend"><span class="tone-low">Forecast</span><span class="tone-moderate">Historical baseline</span><span class="blue">Recent projection</span></div>' : ""}
    ${slots.some((slot) => slot.explanation?.simulated) ? '<span class="pill accent">Includes simulated data</span>' : ""}
    <div class="inline-facts" data-selected-slot aria-live="polite"></div>${details}`;

  const select = (index) => {
    const slot = slots[index];
    if (!slot) return;
    target.querySelector("[data-selected-slot]").innerHTML = `<strong>${time(slot.starts_at)}</strong><span>${percent(slot.occupancy_pct)} occupancy</span><span>${waitLabel}: ${duration(slot.estimated_wait_minutes)}</span><span>${crowd(slot)[0]}</span>
      ${slot.explanation?.summary ? `<p>${escape(slot.explanation.summary)}</p>` : ""}`;
  };
  target.onclick = (event) => {
    const button = event.target.closest("[data-slot]");
    if (button) select(Number(button.dataset.slot));
  };
  if (!available) return;

  const accent = color("--teal");
  const data = slots.map((slot) => slot[key] ?? null);
  const recommendedIndex = recommendation ? slots.findIndex((slot) => Date.parse(slot.starts_at) === Date.parse(recommendation)) : -1;
  const datasets = [{
    label, data, borderColor: accent, backgroundColor: `${accent}20`, fill: true, borderWidth: 2,
    pointRadius: slots.map((_, index) => index === recommendedIndex ? 6 : slots.length <= 16 ? 3 : 0),
    pointBackgroundColor: slots.map((_, index) => index === recommendedIndex ? color("--amber") : accent),
    pointHoverRadius: 5, tension: .27,
  }];
  if (signals && !wait) datasets.push(
    { label: "Historical baseline", data: slots.map((slot) => slot.explanation?.historical_baseline_pct ?? null), borderColor: color("--amber"), borderDash: [4, 3], pointRadius: 0 },
    { label: "Recent projection", data: slots.map((slot) => slot.explanation?.recent_projection_pct ?? null), borderColor: color("--blue"), borderDash: [2, 2], pointRadius: 0 },
  );
  const rendered = graph(target.querySelector("canvas"), slots.map((slot) => time(slot.starts_at)), datasets, { max: wait ? undefined : 100, unit: wait ? " min" : "%", select });
  if (!rendered) chartError(target);
}

export function comparisonGraph(target, baseline, adjusted, wait) {
  if (!baseline?.length && !adjusted?.length) {
    target.innerHTML = notice("No simulation slots", "Change the event window and try again.");
    return;
  }
  const key = wait ? "estimated_wait_minutes" : "occupancy_pct";
  const times = [...new Set([...baseline, ...adjusted].map((slot) => Date.parse(slot.starts_at)))].sort((a, b) => a - b);
  const datasets = [baseline, adjusted].map((slots, index) => {
    const points = new Map(slots.map((slot) => [Date.parse(slot.starts_at), slot[key]]));
    return {
      label: index ? "Adjusted" : "Original",
      data: times.map((timestamp) => points.get(timestamp) ?? null),
      borderColor: index ? color("--teal") : color("--blue"),
      borderDash: index ? [] : [4, 3], pointRadius: 2, borderWidth: 2,
    };
  });
  const hasData = datasets.some(({ data }) => data.some(Number.isFinite));
  target.innerHTML = `${hasData ? `<div class="legend"><span class="tone-low">${icon("chart")} Adjusted</span><span>${icon("chart")} Original</span></div>
    <div class="chart-stage tall"><canvas role="img" aria-label="Original and adjusted ${wait ? "wait" : "occupancy"}; data tables follow."></canvas></div>` :
    notice("Estimates unavailable", "The simulation returned slots without estimates for this view.")}
    ${slotTable(baseline, "Original forecast data", false)}${slotTable(adjusted, "Adjusted forecast data", false)}`;
  if (hasData && !graph(target.querySelector("canvas"), times.map(time), datasets, { unit: wait ? " min" : "%", max: wait ? undefined : 100 })) chartError(target);
}

export function optimizationGraph(target, labels, original, adjusted, illustrative = true) {
  const adjustedLabel = illustrative ? "Illustrative redistribution" : "Optimized arrivals";
  target.innerHTML = `<div class="legend"><span>${icon("chart")} Original arrivals</span><span class="tone-low">${icon("chart")} ${adjustedLabel}</span></div>
    <div class="chart-stage tall"><canvas role="img" aria-label="Original and illustrative redistribution; data table follows."></canvas></div>
    <details class="chart-details"><summary>View arrival data</summary><div class="table-wrap"><table><thead><tr><th scope="col">Time</th><th scope="col">Original</th><th scope="col">${adjustedLabel}</th></tr></thead>
    <tbody>${labels.map((label, index) => `<tr><th scope="row">${label}</th><td>${original[index]}</td><td>${adjusted[index]}</td></tr>`).join("")}</tbody></table></div></details>`;
  const rendered = graph(target.querySelector("canvas"), labels, [
    { label: "Original", data: original, backgroundColor: color("--blue"), borderRadius: 4 },
    { label: adjustedLabel, data: adjusted, backgroundColor: color("--teal"), borderRadius: 4 },
  ], { type: "bar", max: illustrative ? 100 : undefined });
  if (!rendered) chartError(target);
}

export function sparkline(slots = []) {
  if (slots.length < 2 || !slots.some((slot) => Number.isFinite(slot.occupancy_pct))) return "";
  let previous = false;
  const path = slots.map((slot, index) => {
    const valid = Number.isFinite(slot.occupancy_pct);
    const command = previous ? "L" : "M";
    previous = valid;
    return valid ? `${command}${(index / (slots.length - 1) * 58 + 1).toFixed(1)} ${(25 - slot.occupancy_pct * .23).toFixed(1)}` : "";
  }).join(" ");
  return `<svg class="spark" viewBox="0 0 60 26" aria-hidden="true"><path d="${path}" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>`;
}
