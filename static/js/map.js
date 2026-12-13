/* map.js: the interactive map.
   Uses Leaflet with OpenStreetMap tiles. If Leaflet itself cannot load, it
   draws a simple schematic instead, so the page still works. */

const RiskMapView = (() => {
  const COLOURS = { Low: "#34d399", Moderate: "#fbbf24", High: "#f87171" };
  const SVG_NS = "http://www.w3.org/2000/svg";

  let map = null;          // the Leaflet map (null when using the fallback)
  let markerLayer = null;  // a group holding all the markers
  let container, statusEl, onSelect;
  let lastZones = [];

  // One shape per category, so the map can be read without relying on colour alone.
  function shapeSvg(category, size) {
    const c = COLOURS[category];
    const shapes = {
      Low: `<circle cx="12" cy="12" r="9" fill="${c}" stroke="#0a111e" stroke-width="2"/>`,
      Moderate: `<path d="M12 2 22 12 12 22 2 12Z" fill="${c}" stroke="#0a111e" stroke-width="2"/>`,
      High: `<path d="M12 2 23 21H1Z" fill="${c}" stroke="#0a111e" stroke-width="2" stroke-linejoin="round"/>`,
    };
    return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true">${shapes[category]}</svg>`;
  }

  function init(options) {
    container = options.container;
    statusEl = options.statusEl;
    onSelect = options.onSelect;

    if (typeof L === "undefined") {
      showStatus("The map library couldn't load, so a simple schematic is shown instead.");
      return;
    }

    map = L.map(container, { zoomControl: true, scrollWheelZoom: false }).setView([25.4, 51.2], 8);

    let tilesLoaded = 0;
    let warned = false;
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    })
      .on("tileload", () => { tilesLoaded += 1; if (warned) { statusEl.hidden = true; } })
      .on("tileerror", () => {
        if (tilesLoaded === 0 && !warned) {
          warned = true;
          showStatus("The map background couldn't load (no internet connection, or OpenStreetMap is unavailable). The zone markers still work.");
        }
      })
      .addTo(map);

    markerLayer = L.layerGroup().addTo(map);
  }

  function showStatus(message) {
    statusEl.textContent = message;
    statusEl.hidden = false;
  }

  // Draw the given zones. `fit` zooms the map so they are all visible.
  function render(zones, selectedId, fit) {
    lastZones = zones;
    if (!map) {
      renderFallback(zones, selectedId);
      return;
    }

    markerLayer.clearLayers();
    zones.forEach((zone) => {
      const selected = zone.id === selectedId;
      const size = selected ? 34 : 26;
      const marker = L.marker([zone.location.lat, zone.location.lng], {
        icon: L.divIcon({
          className: "marker" + (selected ? " marker--selected" : ""),
          html: shapeSvg(zone.category, size),
          iconSize: [size, size],
          iconAnchor: [size / 2, size / 2],
        }),
        title: `${zone.name}: ${zone.score} (${zone.category})`,
        alt: `${zone.name}, simulated score ${zone.score}, ${zone.category} risk`,
        zIndexOffset: selected ? 1000 : 0,
        keyboard: true,
      });

      // Zone names come from the data file, so they are added as text, never as HTML.
      const tip = document.createElement("span");
      tip.textContent = `${zone.name} · ${zone.score} · ${zone.category}`;
      marker.bindTooltip(tip, { direction: "top", offset: [0, -size / 2] });
      marker.on("click", () => onSelect(zone.id));
      marker.addTo(markerLayer);
    });

    if (fit && zones.length) {
      const bounds = L.latLngBounds(zones.map((z) => [z.location.lat, z.location.lng]));
      map.fitBounds(bounds, { padding: [40, 40], maxZoom: 10 });
    }
  }

  // Move the map to a zone if it is off screen.
  function focus(zone) {
    if (map && zone && !map.getBounds().contains([zone.location.lat, zone.location.lng])) {
      map.panTo([zone.location.lat, zone.location.lng]);
    }
  }

  // Called when the map's box changes size (for example on a phone rotating).
  function resize() {
    if (map) map.invalidateSize();
  }

  // ---- fallback: a plain SVG plot of the zones ----
  function renderFallback(zones, selectedId) {
    container.textContent = "";
    const wrap = document.createElement("div");
    wrap.className = "fallback-map";
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 400 300");
    svg.setAttribute("role", "group");
    svg.setAttribute("aria-label", "Schematic of zone positions");

    const lats = zones.map((z) => z.location.lat);
    const lngs = zones.map((z) => z.location.lng);
    const minLat = Math.min(...lats), maxLat = Math.max(...lats);
    const minLng = Math.min(...lngs), maxLng = Math.max(...lngs);
    const x = (lng) => 40 + ((lng - minLng) / ((maxLng - minLng) || 1)) * 320;
    const y = (lat) => 30 + ((maxLat - lat) / ((maxLat - minLat) || 1)) * 240;

    zones.forEach((zone) => {
      const g = document.createElementNS(SVG_NS, "g");
      g.setAttribute("class", "pt");
      g.setAttribute("tabindex", "0");
      g.setAttribute("role", "button");
      g.setAttribute("aria-label", `${zone.name}, score ${zone.score}, ${zone.category}`);
      const size = zone.id === selectedId ? 24 : 16;
      g.setAttribute("transform", `translate(${x(zone.location.lng) - size / 2} ${y(zone.location.lat) - size / 2})`);
      g.innerHTML = shapeSvg(zone.category, size); // fixed shapes only, no data inside
      const label = document.createElementNS(SVG_NS, "text");
      label.setAttribute("x", size + 4);
      label.setAttribute("y", size / 2 + 4);
      label.textContent = zone.id;
      g.appendChild(label);
      g.addEventListener("click", () => onSelect(zone.id));
      g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(zone.id); } });
      svg.appendChild(g);
    });

    const note = document.createElement("p");
    note.className = "fallback-map__note";
    note.textContent = "Schematic view: zones are placed by their illustrative coordinates.";
    wrap.append(svg, note);
    container.appendChild(wrap);
  }

  return { init, render, focus, resize, COLOURS };
})();
