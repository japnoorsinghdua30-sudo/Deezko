import { api } from "./api.js";
import { booking } from "./bookings.js";
import { dashboard, forecastPage, locationPage, publicPreview } from "./campus.js";
import { disposeCharts } from "./charts.js";
import { admin, getPreferences, intelligence, notifications, settings, technical } from "./intelligence.js";
import { checkIns, optimization, simulator } from "./operations.js";
import { planner, savedPlans } from "./planner.js";
import { demoTime, getVenue, icon, isVenue, page, time } from "./ui.js";

const app = document.querySelector("#application");
const landing = document.querySelector("#landing");
const screen = document.querySelector("#screen");
const guide = document.querySelector("#demo-guide");
const sidebar = document.querySelector("#sidebar");
const menu = document.querySelector("#menu-toggle");
const top = document.querySelector("#campus-clock");
let selected = getVenue(getPreferences().favorite).id;
let demoStep = -1;

document.documentElement.dataset.theme = getPreferences().theme === "light" ? "light" : "dark";

const steps = [
  ["overview", "Meet the five facilities", "Select a campus location and compare the next two forecast hours."],
  ["forecast/college-mess", "See the lunch rush", "Inspect the College Mess series. The date and campus clock are fixed for the demo."],
  ["intelligence", "Explore data fusion", "Open the café data example to see how entry and exit counts become occupancy. Then select a campus source."],
  ["planner/college-mess", "Plan a 20-minute meal", "Submit the pre-filled 12:30 PM to 2:00 PM College Mess visit."],
  ["planner/college-mess", "Inspect the recommended arrival", "Use the result from the recommendation service to inspect arrival, wait, finish, and deadline buffer."],
  ["planner/college-mess", "Check a later arrival", "Open Infeasible arrivals and show the 1:45 PM row and its expected finish."],
  ["simulator/college-mess", "Try a club event", "Run the pre-filled scenario to compare the original and adjusted forecasts."],
  ["booking", "Review Sports Block booking", "Choose an activity and an available slot to create a demonstration reservation."],
  ["optimization", "Redistribute the rush", "Compare the 37.5% illustration, then run a fresh 15-minute optimization scenario."],
  ["technical", "Show the original algorithms", "Walk through the forecasting and scheduling design."],
];

function plannerPage(target, context) {
  target.innerHTML = `${page("Smart Visit Planner", "Find an arrival that fits your deadline, with both trips included.")}
    <div class="split"><section class="panel panel-pad" data-standalone-plan></section>
    <div class="stack"><div data-result aria-live="polite"></div><section class="panel panel-pad" data-saved-plans></section></div></div>`;
  const savedTarget = target.querySelector("[data-saved-plans]");
  savedPlans(savedTarget);
  planner(target.querySelector("[data-standalone-plan]"), {
    savedTarget,
    resultTarget: target.querySelector("[data-result]"),
    venue: context.venue,
    demo: context.demo,
    onVenue: context.select,
  });
}

const routes = {
  overview: dashboard,
  locations: locationPage,
  planner: plannerPage,
  forecast: forecastPage,
  booking,
  "check-ins": checkIns,
  intelligence,
  simulator,
  optimization,
  notifications,
  technical,
  admin,
  settings,
};

function updateClock() {
  const stamp = `${demoStep >= 0 ? "Demo " : ""}${time(demoStep >= 0 ? demoTime : Date.now())} IST`;
  top.textContent = stamp;
  for (const clock of document.querySelectorAll("[data-campus-time]")) clock.textContent = stamp;
}

function setMenu(open, returnFocus = false) {
  sidebar.classList.toggle("is-open", open);
  menu.setAttribute("aria-expanded", String(open));
  menu.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
  if (open) (sidebar.querySelector('[aria-current="page"]') ?? sidebar.querySelector("a")).focus();
  if (returnFocus) menu.focus();
}

function drawGuide() {
  guide.hidden = demoStep < 0;
  if (guide.hidden) return;
  const [, title, description] = steps[demoStep];
  guide.innerHTML = `<div class="demo-guide" aria-label="Guided demonstration"><div>
    <div class="eyebrow accent">Guided demo · Step ${demoStep + 1} of ${steps.length}</div>
    <h2>${title}</h2><p>${description}</p>
  </div><div class="actions">
    <button class="button button-small" type="button" data-demo="reset">Restart Guide</button>
    ${demoStep ? '<button class="button button-small" type="button" data-demo="previous">Back</button>' : ""}
    <button class="button button-small button-primary" type="button" data-demo="${demoStep + 1 === steps.length ? "exit" : "next"}">${demoStep + 1 === steps.length ? "Finish Demo" : "Next"} ${icon("arrow")}</button>
  </div></div>`;
}

function render({ focus = false } = {}) {
  const [route, requested] = location.hash.slice(1).split("/");
  const draw = Object.hasOwn(routes, route) ? routes[route] : undefined;
  app.hidden = !draw;
  landing.hidden = Boolean(draw);
  if (!draw) {
    demoStep = -1;
    screen.replaceChildren();
    disposeCharts();
    document.title = "QueueLess · IIIT Delhi";
    if (route === "how-it-works" || route === "preview") document.getElementById(route).scrollIntoView();
    else window.scrollTo(0, 0);
    if (focus) document.querySelector("#public-content").focus({ preventScroll: true });
    return;
  }

  if (isVenue(requested)) selected = requested;
  const nav = sidebar.querySelector(`[data-nav="${route}"]`);
  document.title = `${nav.textContent.trim()} · QueueLess`;
  for (const link of sidebar.querySelectorAll("[data-nav]")) {
    if (link === nav) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  setMenu(false);
  drawGuide();
  const content = document.createElement("div");
  content.className = "reveal-panel";
  screen.replaceChildren(content);
  disposeCharts();
  draw(content, {
    venue: selected,
    demo: demoStep >= 0,
    select(venue) { selected = getVenue(venue).id; },
  });
  updateClock();
  window.scrollTo(0, 0);
  if (focus) document.querySelector("#content").focus({ preventScroll: true });
}

function moveDemo(index) {
  if (index < 0 || index >= steps.length) return;
  demoStep = index;
  const hash = `#${steps[demoStep][0]}`;
  if (location.hash === hash) {
    // Keep the current planner result across consecutive guide steps.
    if (index === 0) render({ focus: true });
    else {
      drawGuide();
      guide.querySelector('[data-demo="next"]').focus();
    }
  } else location.hash = hash;
}

document.addEventListener("click", (event) => {
  if (event.target.closest("[data-skip]")) {
    event.preventDefault();
    document.querySelector(app.hidden ? "#public-content" : "#content").focus();
    return;
  }
  const button = event.target.closest("[data-demo]");
  if (!button) {
    if (sidebar.classList.contains("is-open") && !event.target.closest("#sidebar, #menu-toggle")) setMenu(false);
    return;
  }

  switch (button.dataset.demo) {
    case "start":
    case "reset":
      api.refresh();
      selected = "college-mess";
      moveDemo(0);
      break;
    case "next": moveDemo(demoStep + 1); break;
    case "previous": moveDemo(demoStep - 1); break;
    case "exit":
      demoStep = -1;
      if (location.hash !== "#overview") location.hash = "overview";
      else render({ focus: true });
      break;
  }
});

menu.addEventListener("click", () => {
  const open = menu.getAttribute("aria-expanded") === "true";
  setMenu(!open, open);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && sidebar.classList.contains("is-open")) setMenu(false, true);
});
window.addEventListener("hashchange", () => render({ focus: true }));
setInterval(updateClock, 30_000);
publicPreview(document.querySelector("#public-preview"));
render();
