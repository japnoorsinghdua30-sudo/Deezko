import { api } from "./api.js";
import {
  apiTime, atCampus, campusInput, dated, demoTime, downloadVisit, duration, escape, failure, field,
  floorSlot, getVenue, icon, loading, locationField, notice, numberField, pairs, panelHead,
  percent, readLocal, shift, time, writeLocal,
} from "./ui.js";

const rejectionLabels = {
  deadline_exceeded: "Finishes after your deadline",
  facility_closed: "Facility closed",
  facility_closed_before_finish: "Facility closes during the visit",
  wait_unavailable: "Wait estimate unavailable",
  maximum_wait_exceeded: "Exceeds your wait limit",
  booking_unavailable: "No reservation capacity",
};

function slotOptions(response, waitLabel) {
  const feasible = (response.alternatives ?? []).slice(0, 12);
  const rejected = (response.rejected_slots ?? []).slice(0, 24);
  return `${feasible.length ? `<details><summary>Alternative times (${response.alternatives.length})</summary>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Alternative visit times"><table><thead><tr><th scope="col">Arrive</th><th scope="col">${waitLabel}</th><th scope="col">Finish</th></tr></thead><tbody>
    ${feasible.map((slot) => `<tr><th scope="row">${dated(slot.arrival_at)}</th><td>${duration(slot.estimated_wait_minutes)}</td><td>${time(slot.finish_at)}</td></tr>`).join("")}
    </tbody></table></div></details>` : ""}
    ${rejected.length ? `<details open><summary>Infeasible arrivals (${response.rejected_slots.length})</summary>
    <div class="table-wrap" tabindex="0" role="region" aria-label="Infeasible visit times"><table><thead><tr><th scope="col">Arrive</th><th scope="col">Reason</th><th scope="col">Expected finish</th></tr></thead><tbody>
    ${rejected.map((slot) => `<tr><th scope="row">${dated(slot.arrival_at)}</th><td>${escape(rejectionLabels[slot.reason] ?? slot.reason)}</td><td>${time(slot.expected_finish_at)}</td></tr>`).join("")}
    </tbody></table></div></details>` : ""}`;
}

export function planner(target, { venue, demo, onVenue, onRecommendation, savedTarget, resultTarget }) {
  let latest;
  let request;
  const start = demo ? new Date(demoTime) : floorSlot(Date.now());
  target.innerHTML = `${panelHead("Smart Visit Planner", "Plan around your schedule · campus time (IST)", "route")}
    <form class="form-grid">
      ${locationField(venue, true)}
      ${field("Earliest available", `<input type="datetime-local" name="earliest" required value="${campusInput(start)}">`, true)}
      ${field("Latest finishing time", `<input type="datetime-local" name="deadline" required value="${campusInput(shift(start, 90))}">`, true)}
      ${numberField("Visit (min)", "visit", 20, 1, 720)}
      ${numberField("Travel (min)", "travel", 0, 0, 240)}
      ${numberField("Return (min)", "return", 0, 0, 240)}
      ${numberField("Max wait (optional)", "wait", "", 0, 720)}
      <button type="submit" class="button button-primary full">${icon("route")} Find My Best Time</button>
    </form>
    ${resultTarget ? "" : '<div class="result" data-result aria-live="polite"></div>'}`;

  const form = target.querySelector("form");
  const result = resultTarget ?? target.querySelector("[data-result]");
  const submit = form.querySelector("button[type=submit]");
  const location = form.elements.venue;
  const clear = () => {
    const hadPlan = Boolean(latest);
    request?.abort();
    latest = undefined;
    result.replaceChildren();
    submit.disabled = false;
    if (hadPlan) onRecommendation?.(null);
  };

  form.addEventListener("input", (event) => {
    clear();
    if (event.target === location) onVenue?.(location.value);
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clear();
    const values = new FormData(form);
    const venueId = values.get("venue");
    const from = atCampus(values.get("earliest"));
    const deadline = atCampus(values.get("deadline"));
    const travel = Number(values.get("travel"));
    const back = Number(values.get("return"));
    const visit = Number(values.get("visit"));
    const waitLimit = values.get("wait") === "" ? null : Number(values.get("wait"));
    if (from >= deadline) {
      result.innerHTML = notice("This window is too short", "Allow enough time for both trips before your deadline.", { error: true });
      return;
    }

    const controller = new AbortController();
    request = controller;
    submit.disabled = true;
    result.innerHTML = loading("Looking for your best time");
    try {
      const response = await api.recommend({
        venue_id: venueId,
        earliest_arrival: apiTime(from),
        finish_by: apiTime(deadline),
        visit_minutes: visit,
        outbound_travel_minutes: travel,
        return_travel_minutes: back,
        ...(waitLimit === null ? {} : { max_wait_minutes: waitLimit }),
      }, AbortSignal.any([controller.signal, AbortSignal.timeout(12_000)]));
      if (!target.isConnected || controller.signal.aborted) return;

      const recommendation = response.recommendation;
      const waitLabel = venueId === "library" ? "Seat availability delay" : venueId === "sports-block" ? "Reservation delay" : "Estimated wait";
      const options = slotOptions(response, waitLabel);
      if (!recommendation) {
        const feasible = response.reason === "no_feasible_slot";
        result.innerHTML = notice(feasible ? "No slot fits this window" : "Not enough data for a plan",
          response.explanation ?? (feasible ? "Try a wider window." : "QueueLess needs a usable estimate for an open slot.")) + options;
        return;
      }

      const wait = recommendation.estimated_wait_minutes;
      const arrival = Date.parse(recommendation.arrival_at);
      const finish = Date.parse(recommendation.finish_at);
      const leave = new Date(recommendation.departure_at);
      const returnAt = new Date(recommendation.return_at);
      if (![wait, arrival, finish, +leave, +returnAt].every(Number.isFinite) || wait < 0 || leave < from || returnAt > deadline || finish < arrival) {
        throw new Error("The service returned an incomplete or out-of-window plan.");
      }
      const buffer = recommendation.deadline_buffer_minutes;
      const plan = {
        id: crypto.randomUUID(),
        venue: venueId,
        leave: leave.toISOString(),
        arrival: new Date(arrival).toISOString(),
        finish: new Date(finish).toISOString(),
        returnAt: returnAt.toISOString(),
        request: waitLimit === null ? {
          venue_id: venueId, earliest_arrival: apiTime(shift(from, travel)),
          finish_by: apiTime(shift(deadline, -back)), visit_minutes: visit,
        } : null,
      };
      latest = plan;
      onRecommendation?.(plan.arrival);

      const timeline = [["Travel", travel], [venueId === "library" ? "Seat delay" : "Wait", wait],
        ...(recommendation.preparation_minutes ? [["Prep", recommendation.preparation_minutes]] : []),
        ["Activity", recommendation.activity_minutes], ["Return", back], ["Buffer", buffer]];
      result.innerHTML = `<section class="result-card">
        <div class="eyebrow accent">${icon("check")} Recommended arrival</div>
        <strong class="result-time numbers">${time(arrival)}</strong>
        <p>${getVenue(venueId).name} · ${duration(wait)} ${waitLabel.toLowerCase()} · Finish ${time(finish)}</p>
        ${recommendation.simulated ? '<span class="pill accent">Simulated data</span>' : ""}
        ${pairs([
          ["Leave at", time(leave)], ["Return by", time(returnAt)],
          ["Activity", duration(recommendation.activity_minutes)], ["Whole visit", duration(recommendation.total_elapsed_minutes)],
          ["Deadline buffer", duration(buffer)],
          ["Expected occupancy", percent(recommendation.expected_occupancy_pct)],
          ["Waiting time saved", duration(recommendation.waiting_time_saved_minutes)],
          ["Data coverage", recommendation.data_coverage ?? "Unavailable"],
        ])}
        <p class="small" data-plan-quiet>Checking quiet windows…</p>
        <ol class="timeline" aria-label="Visit timeline">${timeline.map(([label, minutes]) => `<li><strong>${label}</strong><span>${duration(minutes)}</span></li>`).join("")}</ol>
        <details><summary>Why this time?</summary><p>${escape(response.explanation ?? "Shortest wait within your schedule.")}</p></details>
        ${options}
        <div class="actions"><button class="button button-small" type="button" data-plan="save">Save plan</button>
          <button class="button button-small" type="button" data-plan="export">${icon("calendar")} Export .ics</button></div>
        <p data-plan-status class="small"></p>
      </section>`;

      const slot = floorSlot(arrival);
      api.quiet(venueId, apiTime(slot), apiTime(shift(slot, 120))).then(({ windows }) => {
        if (target.isConnected && latest === plan) {
          const window = windows[0];
          const label = window && Date.parse(window.starts_at) <= arrival ? "Quiet window" : "Next quiet window";
          result.querySelector("[data-plan-quiet]").textContent = window
            ? `${label}: ${time(window.starts_at)} to ${time(window.ends_at)} (${duration(window.duration_minutes)})`
            : "No quiet window in the next two hours.";
        }
      }).catch(() => {
        if (target.isConnected && latest === plan) result.querySelector("[data-plan-quiet]").textContent = "Quiet window unavailable.";
      });
    } catch (error) {
      if (target.isConnected && !controller.signal.aborted) result.innerHTML = failure(error, "Recommendation unavailable", "plan");
    } finally {
      if (request === controller) submit.disabled = false;
    }
  });

  result.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (button?.dataset.retry === "plan") form.requestSubmit();
    if (!latest) return;
    if (button?.dataset.plan === "export") downloadVisit(latest);
    if (button?.dataset.plan !== "save") return;
    const stored = readLocal("plans", []);
    const plans = Array.isArray(stored) ? stored : [];
    const status = result.querySelector("[data-plan-status]");
    if (plans.some((plan) => plan.id === latest.id)) {
      status.textContent = "This plan is already saved on this device.";
    } else if (writeLocal("plans", [latest, ...plans].slice(0, 30))) {
      status.textContent = "Saved on this device.";
      if (savedTarget) savedPlans(savedTarget);
    } else {
      status.textContent = "This browser could not save the plan. You can still export it.";
    }
  });

  return {
    setVenue(id) {
      if (location.value === id) return;
      location.value = id;
      clear();
    },
  };
}

export function savedPlans(target) {
  const stored = readLocal("plans", []);
  const plans = Array.isArray(stored) ? stored.filter((plan) => plan?.id && plan.venue) : [];
  target.innerHTML = `${panelHead("Saved plans", "Stored on this device.", "calendar")}
    ${plans.length ? `<ul class="empty-list">${plans.map((plan, index) => `<li class="notice book-row"><div><strong>${getVenue(plan.venue).name}</strong><p>${escape(dated(plan.arrival))}</p></div><div class="actions">
      <button type="button" class="button button-small" data-export="${index}">Export</button><button type="button" class="button button-small" data-remove="${index}">Remove</button>
    </div></li>`).join("")}</ul>` : notice("No saved visits", "Find a time using the planner, then save it here.")}`;
  target.onclick = (event) => {
    const button = event.target.closest("button");
    if (button?.dataset.export !== undefined) downloadVisit(plans[Number(button.dataset.export)]);
    if (button?.dataset.remove !== undefined) {
      if (writeLocal("plans", plans.filter((_, index) => index !== Number(button.dataset.remove)))) {
        savedPlans(target);
        (target.querySelector("button") ?? target).focus();
      }
    }
  };
}
