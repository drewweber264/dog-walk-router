const map = L.map("map").setView([40.7128, -74.006], 13);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  attribution: "&copy; OpenStreetMap contributors",
  maxZoom: 19,
}).addTo(map);

let routeLayer = null;
let markersLayer = L.layerGroup().addTo(map);
let amenityLayer = L.layerGroup().addTo(map);

let mode = "roundtrip";
document.querySelectorAll(".toggle-option").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".toggle-option").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    mode = btn.dataset.mode;
  });
});

const form = document.getElementById("route-form");
const statusEl = document.getElementById("status");
const submitBtn = document.getElementById("submit-btn");
const statsPanel = document.getElementById("stats");
const statsList = document.getElementById("stats-list");
const candidatesPanel = document.getElementById("candidates");
const candidatesList = document.getElementById("candidates-list");

let lastResponse = null;
let selectedIndex = 0;

function setStatus(msg, isError = false) {
  statusEl.textContent = msg;
  statusEl.className = isError ? "error" : "";
}

function metersToLabel(m, unit) {
  if (unit === "mi") return (m / 1609.34).toFixed(2) + " mi";
  return (m / 1000).toFixed(2) + " km";
}

function renderStats(stats, unit) {
  statsList.innerHTML = "";
  const rows = [
    ["Total distance", metersToLabel(stats.distance_m, unit)],
    ["On calm/residential streets", stats.pct_calm_streets + "%"],
    ["Near green space", stats.pct_green_coverage + "%"],
    ["Near water/dog-park", stats.pct_amenity_coverage + "%"],
  ];
  if (stats.nearby_amenities && stats.nearby_amenities.length) {
    const kinds = stats.nearby_amenities.map((a) => (a.kind === "dog_park" ? "dog park" : "water"));
    rows.push(["Amenities passed", `${stats.nearby_amenities.length} (${kinds.join(", ")})`]);
  }
  if (lastResponse.snap_distance_m > 30) {
    rows.push(["Start snapped to nearest street", Math.round(lastResponse.snap_distance_m) + " m away"]);
  }
  for (const [k, v] of rows) {
    const row = document.createElement("div");
    row.innerHTML = `<dt>${k}</dt><dd>${v}</dd>`;
    statsList.appendChild(row);
  }
  statsPanel.classList.remove("hidden");
}

function renderCandidates(routes, unit) {
  candidatesList.innerHTML = "";
  routes.forEach((r, i) => {
    const card = document.createElement("div");
    card.className = "candidate-card" + (i === selectedIndex ? " active" : "");
    card.innerHTML = `
      <div>
        <div class="label">Option ${i + 1}</div>
        <div class="meta">${metersToLabel(r.stats.distance_m, unit)}</div>
      </div>
      <div class="meta">${r.stats.pct_calm_streets}% calm<br/>${r.stats.pct_green_coverage}% green</div>
    `;
    card.addEventListener("click", () => selectCandidate(i));
    candidatesList.appendChild(card);
  });
  candidatesPanel.classList.remove("hidden");
}

function drawAmenities(amenities) {
  amenityLayer.clearLayers();
  for (const a of amenities) {
    const isDogPark = a.kind === "dog_park";
    L.circleMarker([a.lat, a.lon], {
      radius: 5,
      color: isDogPark ? "#c9740c" : "#1a73e8",
      fillColor: isDogPark ? "#e08a1e" : "#4b96f8",
      fillOpacity: 0.9,
      weight: 1.5,
    })
      .addTo(amenityLayer)
      .bindPopup(isDogPark ? "Dog park" : "Water fountain");
  }
}

function selectCandidate(i) {
  selectedIndex = i;
  const unit = document.getElementById("unit").value;
  const route = lastResponse.routes[i];

  if (routeLayer) map.removeLayer(routeLayer);
  markersLayer.clearLayers();

  const latlngs = route.coords.map(([lon, lat]) => [lat, lon]);
  routeLayer = L.polyline(latlngs, { color: "#2f7a4d", weight: 5, opacity: 0.85 }).addTo(map);

  L.marker([lastResponse.start[1], lastResponse.start[0]]).addTo(markersLayer).bindPopup("Start");
  if (route.stats.destination) {
    L.marker([route.stats.destination[1], route.stats.destination[0]])
      .addTo(markersLayer)
      .bindPopup("Destination");
  }
  if (route.stats.turnaround) {
    L.marker([route.stats.turnaround[1], route.stats.turnaround[0]])
      .addTo(markersLayer)
      .bindPopup("Turnaround point");
  }

  map.fitBounds(routeLayer.getBounds(), { padding: [30, 30] });
  renderStats(route.stats, unit);
  renderCandidates(lastResponse.routes, unit);
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const address = document.getElementById("address").value;
  const distance = document.getElementById("distance").value;
  const unit = document.getElementById("unit").value;

  submitBtn.disabled = true;
  submitBtn.textContent = "Finding route...";
  setStatus("Geocoding address and pulling street data from OpenStreetMap (this can take up to ~30s)...");
  statsPanel.classList.add("hidden");
  candidatesPanel.classList.add("hidden");

  try {
    const resp = await fetch("/api/route", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ address, distance, unit, mode }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      setStatus(data.error || "Something went wrong.", true);
      return;
    }

    lastResponse = data;
    selectedIndex = 0;
    drawAmenities(data.amenities || []);
    selectCandidate(0);
    setStatus(`${data.routes.length} route option(s) found near "${data.address}".`);
  } catch (err) {
    setStatus("Network error: " + err.message, true);
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Find route";
  }
});
