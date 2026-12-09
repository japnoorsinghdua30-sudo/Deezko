export const VENUES = [
  { id: "college-mess", name: "College Mess", icon: "meal", type: "Dining hall", purpose: "Best meal time" },
  { id: "canteen", name: "Canteen", icon: "canteen", type: "Campus food", purpose: "Best visiting time" },
  { id: "library", name: "Library", icon: "book", type: "Study space", purpose: "Recommended study time" },
  { id: "sports-block", name: "Sports Block", icon: "sport", type: "Recreation", purpose: "Recommended arrival" },
  { id: "brew-bakes", name: "Brew Bakes", icon: "coffee", type: "Coffee & snacks", purpose: "Recommended coffee break" },
];
export const getVenue = (id) => VENUES.find((venue) => venue.id === id) ?? VENUES[0];
export const isVenue = (id) => VENUES.some((venue) => venue.id === id);
export const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
export const tile = (name) => `<span class="icon-tile">${icon(name)}</span>`;
export const campusTZ = "Asia/Kolkata";
const hours = new Intl.DateTimeFormat("en-IN", { timeZone: campusTZ, hour: "numeric", minute: "2-digit", hour12: true });
const fmtDate = new Intl.DateTimeFormat("en-IN", { timeZone: campusTZ, day: "numeric", month: "short" });
const fmtDay = new Intl.DateTimeFormat("en-CA", { timeZone: campusTZ, year: "numeric", month: "2-digit", day: "2-digit" });
const fmt24 = new Intl.DateTimeFormat("en-GB", { timeZone: campusTZ, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const fmtNumber = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 });

export function escape(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

export function time(value) {
  const date = new Date(value ?? NaN);
  return Number.isNaN(date.getTime()) ? "Unavailable" : hours.format(date).toUpperCase();
}

export function dated(value) {
  const date = new Date(value ?? NaN);
  return Number.isNaN(date.getTime()) ? "Unavailable" : `${fmtDate.format(date)} · ${time(date)}`;
}

export const day = (value = Date.now()) => fmtDay.format(new Date(value));
export const campusInput = (value) => `${day(value)}T${fmt24.format(new Date(value))}`;
export const apiTime = (value) => new Date(value).toISOString().replace(/\.\d{3}Z$/, "Z");
export const atCampus = (value) => new Date(`${value}:00+05:30`);
export const shift = (value, minutes) => new Date(new Date(value).getTime() + minutes * 60_000);
export const floorSlot = (value) => new Date(Math.floor(new Date(value).getTime() / 900_000) * 900_000);
export const duration = (value) => Number.isFinite(value) ? `${value} min` : "Unavailable";
export const percent = (value) => Number.isFinite(value) ? `${fmtNumber.format(value)}%` : "Unavailable";
export const demoTime = "2026-12-09T12:30:00+05:30";

export function crowd(slot) {
  if (slot?.is_closed) return ["Closed", "unknown"];
  const value = slot?.occupancy_pct;
  if (!Number.isFinite(value)) return ["Unavailable", "unknown"];
  if (value >= 75) return ["High", "high"];
  if (value >= 50) return ["Moderate", "moderate"];
  return ["Low", "low"];
}

export function badge(slot) {
  const [label, tone] = crowd(slot);
  return `<span class="pill tone-${tone}"><span class="status-dot"></span>${label}</span>`;
}

export function notice(title, description, { retry, error = false, loading = false } = {}) {
  return `<div class="notice${error ? " error" : ""}${loading ? " is-loading" : ""}" role="${error ? "alert" : "status"}">
    <h3>${icon(loading ? "signal" : "info")} ${escape(title)}</h3><p>${escape(description)}</p>
    ${retry ? `<button class="button button-small" type="button" data-retry="${retry}">Try again</button>` : ""}
  </div>`;
}

export const loading = (title) => notice(title, "Contacting the QueueLess service…", { loading: true });
export function failure(error, title, retry) {
  return notice(title, error.message, { error: error.code !== "pending", retry });
}

export function page(title, description, actions = "", section = "IIIT Delhi Campus") {
  return `<header class="page-head"><div><div class="eyebrow"><span class="status-dot teal"></span>${section}</div>
    <h1>${title}</h1><p>${description}</p></div>${actions ? `<div class="actions">${actions}</div>` : ""}</header>`;
}

export function panelHead(title, description = "", symbol = "") {
  return `<header class="panel-head"><div><h2>${symbol ? icon(symbol) : ""}${title}</h2>${description ? `<p>${description}</p>` : ""}</div></header>`;
}

export function pairs(items, className = "metric-pairs") {
  return `<dl class="${className} numbers">${items.map(([label, value]) => `<div><dt>${escape(label)}</dt><dd>${escape(value)}</dd></div>`).join("")}</dl>`;
}

export function link(href, label, symbol = "arrow", primary = false) {
  return `<a class="button button-small${primary ? " button-primary" : ""}" href="#${href}">${icon(symbol)}${label}</a>`;
}

export const field = (label, input, full = false) => `<label class="field${full ? " full" : ""}"><span>${label}</span>${input}</label>`;
export const numberField = (label, name, value, min, max, full = false) => field(label,
  `<input type="number" name="${name}" value="${value}" min="${min}" max="${max}" step="1" ${value !== "" ? "required" : ""}>`, full);
export const locationField = (selected, full = false) => field("Location",
  `<select name="venue" required>${VENUES.map(({ id, name }) => `<option value="${id}"${selected === id ? " selected" : ""}>${name}</option>`).join("")}</select>`, full);

export function readLocal(key, initial) {
  try { return JSON.parse(localStorage.getItem(`queueless:${key}`)) ?? initial; }
  catch { return initial; }
}
export function writeLocal(key, value) {
  try {
    localStorage.setItem(`queueless:${key}`, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

export function downloadVisit(plan) {
  const utc = (value) => new Date(value).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  const ical = [
    "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//QueueLess//Campus Visit//EN",
    "BEGIN:VEVENT", `UID:${plan.id}@queueless.local`, `DTSTAMP:${utc(Date.now())}`,
    `DTSTART:${utc(plan.leave)}`, `DTEND:${utc(plan.returnAt)}`,
    `SUMMARY:QueueLess visit to ${getVenue(plan.venue).name}`, "END:VEVENT", "END:VCALENDAR", "",
  ].join("\r\n");
  const url = URL.createObjectURL(new Blob([ical], { type: "text/calendar;charset=utf-8" }));
  const link = Object.assign(document.createElement("a"), { href: url, download: "queueless-visit.ics" });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1_000);
}
