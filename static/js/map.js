/* map.js: the interactive map.
   Uses Leaflet with OpenStreetMap tiles. Three layers, bottom to top:
     1. country outlines (Natural Earth), filled with the country's category colour
     2. earthquakes (USGS), as circles sized by magnitude, which can be switched off
     3. one marker per country on its capital, with a different shape per category
   If Leaflet itself cannot load, it draws a simple schematic instead. */

const RiskMapView = (() => {
  const COLOURS = { Low: "#34d399", Moderate: "#fbbf24", High: "#f87171" };
  const SVG_NS = "http://www.w3.org/2000/svg";

  const QUAKE_COLOUR = "#c4b5fd";

  let map = null;          // the Leaflet map (null when using the fallback)
  let markerLayer = null;  // a group holding all the markers
  let shapeLayer = null;   // the country outlines
  let quakeLayer = null;   // the earthquakes
  let container, statusEl, onSelect;
  let lastZones = [];
  let lastSelectedId = null;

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

    map = L.map(container, { zoomControl: true, scrollWheelZoom: false }).setView([24.5, 51.5], 5);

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
          showStatus("The map background couldn't load (no internet connection, or OpenStreetMap is unavailable). The country shapes and markers still work.");
        }
      })
      .addTo(map);

    quakeLayer = L.layerGroup().addTo(map);
    markerLayer = L.layerGroup().addTo(map);
  }

  // ---- country outlines ----
  function setShapes(geojson) {
    if (!map) return;
    shapeLayer = L.geoJSON(geojson, {
      style: (feature) => shapeStyle(feature.properties.iso3),
      onEachFeature: (feature, layer) => {
        layer.on("click", () => {
          if (lastZones.some((z) => z.id === feature.properties.iso3)) onSelect(feature.properties.iso3);
        });
      },
    }).addTo(map);
    shapeLayer.bringToBack();
    restyleShapes();
  }

  function shapeStyle(iso3) {
    const zone = lastZones.find((z) => z.id === iso3);
    if (!zone) {  // filtered out: drawn faintly so the map still shows the region
      return { color: "#3a4a66", weight: 1, fillColor: "#3a4a66", fillOpacity: 0.12 };
    }
    const selected = zone.id === lastSelectedId;
    return {
      color: selected ? "#22d3ee" : COLOURS[zone.category],
      weight: selected ? 3 : 1.5,
      fillColor: COLOURS[zone.category],
      fillOpacity: selected ? 0.45 : 0.28,
    };
  }

  function restyleShapes() {
    if (!shapeLayer) return;
    shapeLayer.eachLayer((layer) => {
      layer.setStyle(shapeStyle(layer.feature.properties.iso3));
      const zone = lastZones.find((z) => z.id === layer.feature.properties.iso3);
      const tip = document.createElement("span");
      tip.textContent = zone ? `${zone.name} · ${zone.score} · ${zone.category}` : layer.feature.properties.name;
      layer.bindTooltip(tip, { sticky: true });
    });
  }

  // ---- earthquakes ----
  function setEarthquakes(quakes) {
    if (!map) return;
    quakeLayer.clearLayers();
    quakes.forEach((quake) => {
      const circle = L.circleMarker([quake.lat, quake.lng], {
        radius: Math.max(3, (quake.magnitude - 4) * 4),
        color: QUAKE_COLOUR, weight: 1, fillColor: QUAKE_COLOUR, fillOpacity: 0.35,
      });
      const tip = document.createElement("span");
      tip.textContent = `M${quake.magnitude.toFixed(1)} · ${quake.place} · ${quake.time.slice(0, 10)}`;
      circle.bindTooltip(tip);
      circle.addTo(quakeLayer);
    });
  }

  function showEarthquakes(visible) {
    if (!map) return;
    if (visible) quakeLayer.addTo(map); else quakeLayer.remove();
  }

  function showStatus(message) {
    statusEl.textContent = message;
    statusEl.hidden = false;
  }

  // Draw the given zones. `fit` zooms the map so they are all visible.
  function render(zones, selectedId, fit) {
    lastZones = zones;
    lastSelectedId = selectedId;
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
        alt: `${zone.name}, peril score ${zone.score}, ${zone.category}`,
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

    restyleShapes();

    if (fit && zones.length) {
      // Fit the outlines of the countries shown, or their capitals if the outlines haven't loaded.
      let bounds = null;
      if (shapeLayer) {
        shapeLayer.eachLayer((layer) => {
          if (zones.some((z) => z.id === layer.feature.properties.iso3)) {
            bounds = bounds ? bounds.extend(layer.getBounds()) : L.latLngBounds(layer.getBounds().getSouthWest(), layer.getBounds().getNorthEast());
          }
        });
      }
      if (!bounds) bounds = L.latLngBounds(zones.map((z) => [z.location.lat, z.location.lng]));
      map.fitBounds(bounds, { padding: [30, 30], maxZoom: 8 });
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
      g.setAttribute("aria-label", `${zone.name}, peril score ${zone.score}, ${zone.category}`);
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
    note.textContent = "Schematic view: each country is placed at its capital.";
    wrap.append(svg, note);
    container.appendChild(wrap);
  }

  return { init, render, focus, resize, setShapes, setEarthquakes, showEarthquakes, COLOURS, QUAKE_COLOUR };
})();
