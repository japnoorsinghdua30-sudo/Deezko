import { api } from "./api.js";
import {
  dated, day, escape, failure, field, loading, notice, numberField, page, panelHead, shift, time,
} from "./ui.js";

const tokenKey = "queueless:demo-booking-owner";
let ephemeralToken;

function token() {
  try { return sessionStorage.getItem(tokenKey) ?? ephemeralToken; }
  catch { return ephemeralToken; }
}

function keepToken(value) {
  if (!value) return;
  ephemeralToken = value;
  try { sessionStorage.setItem(tokenKey, value); } catch { /* The active page can still manage its own reservations. */ }
}

export function clearBookingOwner() {
  ephemeralToken = undefined;
  try { sessionStorage.removeItem(tokenKey); } catch { /* The token in memory was cleared. */ }
}

export function booking(target) {
  const today = day();
  const last = day(shift(Date.now(), 13 * 1_440));
  target.innerHTML = `${page("Sports Booking", "Explore available Sports Block slots and manage your demo reservations.",
    '<span class="pill accent">Demonstration only</span>')}
    <div class="split">
      <section class="panel panel-pad">${panelHead("Reservation calendar", "Demo reservations · campus time (IST)", "calendar")}
        <form class="form-grid">
          ${field("Date (IST)", `<input type="date" name="date" value="${today}" min="${today}" max="${last}" required>`)}
          ${field("Activity", '<select name="activity" disabled><option>Loading…</option></select>')}
          ${numberField("Participants", "party", 1, 1, 100)}
          <div class="full" data-slots aria-live="polite"></div>
        </form>
        <div class="result" data-booking-status aria-live="polite"></div>
      </section>
      <section class="panel panel-pad">${panelHead("Your demo reservations", "Available in this browser tab. Separate from IIIT Delhi’s reservation service.", "sport")}
        <div data-reservations aria-live="polite"></div>
      </section>
    </div>`;
  const form = target.querySelector("form");
  const results = target.querySelector("[data-slots]");
  const reservations = target.querySelector("[data-reservations]");
  const status = target.querySelector("[data-booking-status]");
  let availability;
  let version = 0;
  let busy = false;

  const activity = () => availability?.activities.find((item) => item.id === form.elements.activity.value);
  const list = () => availability?.bookings ?? [];

  function renderSlots() {
    const selected = activity();
    if (!selected) return;
    const party = Number(form.elements.party.value);
    results.innerHTML = selected.slots.length ? `<p class="small">Activity capacity: ${escape(selected.capacity)}. Availability reflects current demo demand and capacity.</p>
      <div class="booking-slots">${selected.slots.map((slot, index) => `<button type="button" class="button button-small" data-reserve="${index}"${busy || !party || slot.available_places < party ? " disabled" : ""}>
        <strong>${time(slot.starts_at)}–${time(slot.ends_at)}</strong><span>${slot.available_places ? `${escape(slot.available_places)} places available` : "Unavailable"}</span></button>`).join("")}</div>`
      : notice("No upcoming slots", "Select another date or activity.");
  }

  function owned() {
    reservations.innerHTML = list().length ? `<ul class="empty-list">${list().map((entry) => {
      const name = availability.activities.find((item) => item.id === entry.activity)?.name ?? entry.activity;
      return `<li class="notice book-row"><div><strong>${escape(name)}</strong><p>${dated(entry.starts_at)}–${time(entry.ends_at)} · ${escape(entry.party_size)} participant(s)</p>
      <span class="pill ${entry.cancelled_at ? "" : "accent"}">${entry.cancelled_at ? "Canceled" : "Reserved"}</span></div>
      ${entry.cancelled_at || Date.parse(entry.starts_at) <= Date.now() ? "" : `<button type="button" class="button button-small" data-cancel="${Number(entry.id)}" ${busy ? "disabled" : ""}>Cancel</button>`}</li>`;
    }).join("")}</ul>` : notice("No reservations in this tab", "Choose an available slot to create your first demo booking.");
  }

  async function load() {
    const current = ++version;
    const date = form.elements.date.value;
    results.innerHTML = loading("Loading available slots");
    const select = form.elements.activity;
    select.disabled = true;
    const previous = select.value;
    try {
      availability = undefined;
      const data = await api.bookings(date, token());
      if (!target.isConnected || version !== current) return;
      availability = data;
      select.innerHTML = data.activities.map((item) => `<option value="${escape(item.id)}">${escape(item.name)}</option>`).join("");
      if (data.activities.some((item) => item.id === previous)) select.value = previous;
      select.disabled = !data.activities.length;
      if (data.activities.length) renderSlots();
      else results.innerHTML = notice("Activity catalog empty", "No demo activities are configured for Sports Block.");
      owned();
    } catch (error) {
      if (!target.isConnected || version !== current) return;
      results.innerHTML = failure(error, "Booking calendar unavailable", "booking");
      reservations.innerHTML = notice("Reservations unavailable", "Your reservations require the demo booking service.");
    }
  }

  async function mutate(operation, title) {
    if (busy) return;
    busy = true;
    renderSlots();
    owned();
    status.innerHTML = loading(title);
    try {
      const data = await operation();
      keepToken(data.owner_token);
      if (target.isConnected) status.innerHTML = notice(data.booking.cancelled_at ? "Reservation canceled" : "Demo reservation confirmed", dated(data.booking.starts_at));
    } catch (error) {
      if (target.isConnected) status.innerHTML = failure(error, "Booking could not be changed");
    } finally {
      busy = false;
      if (target.isConnected) load();
    }
  }

  form.addEventListener("submit", (event) => event.preventDefault());
  form.elements.date.addEventListener("change", () => {
    if (form.elements.date.reportValidity()) load();
  });
  form.elements.activity.addEventListener("change", renderSlots);
  form.elements.party.addEventListener("input", renderSlots);
  target.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (button?.dataset.retry === "booking") load();
    if (button?.dataset.reserve !== undefined && form.reportValidity()) {
      const selected = activity();
      const slot = selected?.slots[Number(button.dataset.reserve)];
      if (!slot) return;
      const size = Number(form.elements.party.value);
      mutate(() => api.book({ activity: selected.id, starts_at: slot.starts_at, ends_at: slot.ends_at, party_size: size }, token()), "Creating reservation");
    }
    if (button?.dataset.cancel !== undefined) mutate(() => api.cancelBooking(button.dataset.cancel, token()), "Canceling reservation");
  });
  load();
}
