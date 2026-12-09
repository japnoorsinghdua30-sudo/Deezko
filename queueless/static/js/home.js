async function loadVenues() {
  const section = document.querySelector("[data-venues-url]");
  const status = document.querySelector("#venue-status");
  const list = document.querySelector("#venues");

  try {
    const response = await fetch(section.dataset.venuesUrl);
    if (!response.ok) {
      throw new Error("Venue request failed");
    }

    const { venues } = await response.json();
    for (const venue of venues) {
      const item = document.createElement("li");
      item.textContent = venue.name;
      list.append(item);
    }
    status.textContent = venues.length ? "" : "No venues available.";
  } catch {
    status.textContent = "Campus venues are temporarily unavailable.";
  }
}

loadVenues();

if (window.Chart) {
  const canvas = document.querySelector("#forecast");
  const slots = JSON.parse(canvas.dataset.slots);
  canvas.hidden = false;
  new window.Chart(canvas, {
    type: "line",
    data: {
      labels: slots.map(([time]) => time),
      datasets: [{
        label: "Estimated occupancy (%)",
        data: slots.map(([, occupancy]) => occupancy),
        borderColor: "#165e53",
      }],
    },
    options: {
      scales: { y: { min: 0, max: 100 } },
    },
  });
}
