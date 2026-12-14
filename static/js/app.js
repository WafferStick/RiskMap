/* app.js: the conductor.
   It keeps one "state" object, asks the server for data, and tells the map,
   charts, list and details panel to redraw whenever something changes.
   Because every part is drawn from the same state, they always agree. */

(() => {
  const state = {
    model: null,      // weights, thresholds and indicator names from /api/model
    summary: null,    // dashboard figures from /api/summary
    zones: [],        // zones currently shown (after filters) from /api/zones
    selectedId: null, // the zone whose details are open
    filters: { category: "all", q: "", sort: "" },
    zonesFailed: false, // true when the last zone request failed
    quakesFailed: false, // true when the earthquake layer couldn't load
  };
  let zoneRequest = 0; // used to ignore out-of-date replies when filters change quickly

  const $ = (id) => document.getElementById(id);

  // Small helper to build HTML elements safely: all text is set with textContent.
  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    if (props.className) node.className = props.className;
    if (props.text !== undefined) node.textContent = props.text;
    Object.entries(props.attrs || {}).forEach(([name, value]) => node.setAttribute(name, value));
    children.flat().forEach((child) => {
      if (child === null || child === undefined || child === false) return;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    });
    return node;
  }

  const fmt = (n) => (Number.isInteger(n) ? String(n) : n.toFixed(1));
  const badge = (category) => el("span", { className: `badge badge--${category.toLowerCase()}`, text: category });
  const longDate = (iso) => {
    const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
    return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  };
  // Only real web links become links; anything else is shown as plain text.
  const safeLink = (url, text) => (typeof url === "string" && url.startsWith("https://")
    ? el("a", { text, attrs: { href: url, target: "_blank", rel: "noopener noreferrer" } })
    : el("span", { text }));

  // ---------------------------------------------------------------- alerts
  function showAlert(message, kind = "error", retry = null, details = null) {
    const box = el("div", { className: `alert alert--${kind}`, attrs: { role: kind === "error" ? "alert" : "status" } },
      el("span", { text: message }));
    if (details) box.append(details);
    if (retry) {
      const button = el("button", { className: "btn btn--ghost", text: "Try again", attrs: { type: "button" } });
      button.addEventListener("click", () => { box.remove(); retry(); });
      box.append(button);
    }
    $("alerts").append(box);
  }

  function showProblems(problems) {
    if (!problems || !problems.length) return;
    const list = el("ul", {}, problems.map((p) => el("li", { text: `${p.id}: ${p.errors.join(" ")}` })));
    showAlert(`${problems.length} countr${problems.length === 1 ? "y was" : "ies were"} left out because the data was invalid:`, "warn", null, list);
  }

  // ---------------------------------------------------------- start-up
  async function start() {
    $("alerts").textContent = "";
    try {
      const [model, summary] = await Promise.all([RiskApi.getModel(), RiskApi.getSummary()]);
      state.model = model;
      state.summary = summary;
    } catch (error) {
      showAlert(`The dashboard couldn't load: ${error.message}`, "error", start);
      $("detail").replaceChildren(el("p", { className: "empty", text: "No data to show." }));
      return;
    }

    renderKpis();
    renderIndicators();
    renderMethod();
    renderSources();
    buildTryForm();
    loadMapLayers();   // outlines and earthquakes: extras, so they load in the background
    showProblems(state.summary.problems);
    RiskCharts.updateCategories(state.summary.summary.counts);
    await loadZones(true);
  }

  // Ask the server for the zones that match the current filters.
  async function loadZones(fit = false) {
    const thisRequest = ++zoneRequest;
    try {
      const data = await RiskApi.getZones(state.filters);
      if (thisRequest !== zoneRequest) return; // a newer request has started; ignore this reply
      state.zones = data.zones;
      state.zonesFailed = false;
      $("count").textContent = `Showing ${data.count} of ${data.total} countries`;
    } catch (error) {
      if (thisRequest !== zoneRequest) return;
      // Never leave old numbers on screen when new ones failed to load.
      state.zones = [];
      state.zonesFailed = true;
      $("count").textContent = "";
      showAlert(`Countries couldn't load: ${error.message}`, "error", () => loadZones(true));
    }

    // Keep the selection if it is still visible; otherwise pick the first zone shown.
    if (!state.zones.some((z) => z.id === state.selectedId)) {
      state.selectedId = state.zones.length ? state.zones[0].id : null;
    }
    RiskMapView.render(state.zones, state.selectedId, fit);
    renderList();
    renderSelection();
  }

  function select(zoneId) {
    if (zoneId === state.selectedId) return;
    state.selectedId = zoneId;
    RiskMapView.render(state.zones, state.selectedId, false);
    RiskMapView.focus(selectedZone());
    renderList();
    renderSelection();
  }

  const selectedZone = () => state.zones.find((z) => z.id === state.selectedId) || null;

  // ------------------------------------------------------------ rendering
  function renderKpis() {
    const s = state.summary.summary;
    const t = state.summary.thresholds;
    $("kpi-total").textContent = s.total_zones;
    $("kpi-low").textContent = s.counts.Low;
    $("kpi-moderate").textContent = s.counts.Moderate;
    $("kpi-high").textContent = s.counts.High;
    $("kpi-average").textContent = s.average_score === null ? "–" : fmt(s.average_score);
    $("kpi-low-sub").textContent = `score below ${fmt(t.moderate_from)}`;
    $("kpi-moderate-sub").textContent = `score ${fmt(t.moderate_from)} to under ${fmt(t.high_from)}`;
    $("kpi-high-sub").textContent = `score ${fmt(t.high_from)} or more`;
    if (s.highest_zone) {
      const button = el("button", { className: "linklike", text: s.highest_zone.name, attrs: { type: "button" } });
      button.addEventListener("click", () => showZone(s.highest_zone.id));
      $("kpi-highest").replaceChildren(button);
      $("kpi-highest-sub").textContent = `${s.highest_zone.id} · score ${fmt(s.highest_zone.score)}`;
    }
    const data = state.summary.data;
    if (data && data.retrieved) {
      $("data-badge").textContent = data.simulated ? "Simulated data" : `Real data · ${longDate(data.retrieved)}`;
    }
  }

  // The map's extra layers. If they fail, the scores still work, so this only shows a note.
  async function loadMapLayers() {
    try {
      RiskMapView.setShapes(await RiskApi.getShapes());
      RiskMapView.render(state.zones, state.selectedId, true);
    } catch (error) {
      showAlert(`The country outlines couldn't load, so only the capital markers are shown. (${error.message})`, "warn");
    }
    try {
      const data = await RiskApi.getEarthquakes();
      RiskMapView.setEarthquakes(data.earthquakes);
    } catch (error) {
      state.quakesFailed = true;
      $("toggle-quakes").disabled = true;
      showAlert(`The earthquake layer couldn't load. (${error.message})`, "warn");
    }
  }

  function renderSources() {
    const data = state.summary.data || {};
    const items = (data.sources || []).map((source) =>
      el("li", {},
        el("p", { className: "sources__name" }, safeLink(source.url, source.name), el("span", { className: "muted", text: ` · ${source.publisher}` })),
        el("p", { className: "sources__use", text: source.used_for })));
    $("sources-list").replaceChildren(...items);
    if (data.retrieved) $("sources-note").textContent = `Downloaded on ${longDate(data.retrieved)} with scripts/update_data.py`;
  }

  // Select a zone even if the current filters hide it, by clearing them first.
  async function showZone(zoneId) {
    if (!state.zones.some((z) => z.id === zoneId)) {
      resetFilterControls();
      await loadZones(true);
    }
    select(zoneId);
    $("detail").scrollIntoView({ block: "nearest" });
  }

  function renderIndicators() {
    const cards = state.summary.summary.indicators.map((ind) =>
      el("article", { className: "ind-card" },
        el("p", { className: "ind-card__label", text: ind.label }),
        el("p", { className: "ind-card__value" }, fmt(ind.average), el("small", { text: " average" })),
        (() => {
          const range = el("div", { className: "ind-card__range", attrs: { "aria-hidden": "true" } });
          const bar = el("i");
          bar.style.left = `${ind.min}%`;
          bar.style.width = `${Math.max(ind.max - ind.min, 1)}%`;
          range.append(bar);
          return range;
        })(),
        el("p", { className: "ind-card__meta", text: `Range ${fmt(ind.min)}–${fmt(ind.max)} · highest: ${ind.highest_zone.name}` }),
      ));
    $("indicator-grid").replaceChildren(...cards);
  }

  function renderMethod() {
    const { indicators, weights, thresholds } = state.model;
    const parts = indicators.map((i) => `${i.label} × ${weights[i.key].toFixed(2)}`);
    $("formula").textContent = `Risk score =\n  ${parts.join("\n+ ")}`;

    const rows = indicators.map((i) => {
      const bar = el("i");
      bar.style.width = `${(weights[i.key] / Math.max(...Object.values(weights))) * 100}%`;
      return el("div", { className: "weight-row" },
        el("span", { text: i.label }),
        el("div", { className: "mini-bar", attrs: { "aria-hidden": "true" } }, bar),
        el("span", { className: "num", text: `${Math.round(weights[i.key] * 100)}%` }));
    });
    $("weights").replaceChildren(...rows);

    const band = (label, from, to, colour) => {
      const div = el("div", { text: `${label} ${fmt(from)}–${to}` });
      div.style.flex = String(Math.max(to - from, 8));
      div.style.background = colour;
      return div;
    };
    $("scale").replaceChildren(
      band("Low", 0, `${fmt(thresholds.moderate_from)}`, RiskMapView.COLOURS.Low),
      band("Moderate", thresholds.moderate_from, `${fmt(thresholds.high_from)}`, RiskMapView.COLOURS.Moderate),
      band("High", thresholds.high_from, "100", RiskMapView.COLOURS.High),
    );
  }

  function renderList() {
    const items = state.zones.map((zone) => {
      const shape = el("span", { className: `shape shape--${zone.category.toLowerCase()}`, attrs: { "aria-hidden": "true" } });
      const button = el("button", { attrs: { type: "button", "aria-current": String(zone.id === state.selectedId) } },
        shape,
        el("span", { className: "zlabel" }, el("span", { className: "zid", text: zone.id }), el("span", { className: "zname", text: zone.name.split("·").pop().trim() })),
        el("span", { className: "zscore", text: fmt(zone.score) }));
      button.setAttribute("aria-label", `${zone.name}, peril score ${fmt(zone.score)}, ${zone.category}`);
      button.addEventListener("click", () => select(zone.id));
      return el("li", {}, button);
    });
    $("zone-list").replaceChildren(...(items.length ? items : [el("li", { className: "empty", text: state.zonesFailed ? "Countries couldn't load." : "No countries match these filters." })]));
  }

  function renderSelection() {
    const zone = selectedZone();
    RiskCharts.updateScores(state.zones, state.selectedId, state.model.thresholds);
    const averages = Object.fromEntries(state.summary.summary.indicators.map((i) => [i.key, i.average]));
    RiskCharts.updateSelected(zone, state.model, averages);
    $("radar-title").textContent = zone ? `Peril profile · ${zone.name}` : "Peril profile";
    $("contrib-title").textContent = zone ? `What makes up ${zone.name}'s score` : "What makes up the score";
    renderProfile(zone);

    if (!zone) {
      $("detail").replaceChildren(el("p", { className: "empty", text: "No country selected. Change the filters or select Reset filters." }));
      return;
    }

    const { thresholds, indicators, weights } = state.model;
    const gauge = el("div", { className: "gauge", attrs: { role: "img", "aria-label": `Score ${fmt(zone.score)} on a 0 to 100 scale` } });
    gauge.style.setProperty("--m", `${thresholds.moderate_from}%`);
    gauge.style.setProperty("--h", `${thresholds.high_from}%`);
    const pin = el("span", { className: "gauge__pin" });
    pin.style.left = `${zone.score}%`;
    gauge.append(pin);

    const rows = indicators.map((ind) => {
      const bar = el("i");
      bar.style.width = `${zone.indicators[ind.key]}%`;
      return el("tr", { className: ind.key === zone.top_factor ? "top" : "" },
        el("td", {}, ind.label, el("div", { className: "mini-bar", attrs: { "aria-hidden": "true" } }, bar)),
        el("td", { className: "num", text: fmt(zone.indicators[ind.key]) }),
        el("td", { className: "num", text: `× ${weights[ind.key].toFixed(2)}` }),
        el("td", { className: "num", text: fmt(zone.contributions[ind.key]) }));
    });
    const table = el("table", { className: "ind-table" },
      el("thead", {}, el("tr", {},
        el("th", { text: "Peril" }), el("th", { className: "num", text: "Value" }),
        el("th", { className: "num", text: "Weight" }), el("th", { className: "num", text: "Points" }))),
      el("tbody", {}, rows));

    $("detail").replaceChildren(
      el("div", {},
        el("p", { className: "detail__id", text: zone.id }),
        el("h2", { className: "detail__name", text: zone.name }),
        zone.description ? el("p", { className: "detail__desc", text: zone.description }) : null),
      el("div", { className: "score-row" },
        el("p", { className: "score" }, fmt(zone.score), el("small", { text: " / 100" })),
        badge(zone.category)),
      el("div", {}, gauge, el("div", { className: "gauge-labels" },
        el("span", { text: "0" }), el("span", { text: "Peril score" }), el("span", { text: "100" }))),
      el("p", { className: "explain", text: zone.explanation }),
      table,
    );
  }

  // ------------------------------------------------------- country profile
  const LEVEL_ORDER = ["High", "Medium", "Low", "Very low", "No Data"];
  const levelClass = (level) => `level level--${level.toLowerCase().replace(/\s+/g, "")}`;

  function renderProfile(zone) {
    const box = $("profile");
    if (!zone) { box.replaceChildren(); box.hidden = true; return; }
    box.hidden = false;
    const ctx = zone.context || {};
    const cards = [informCard(zone, ctx.inform), hazardCard(ctx.thinkhazard || []), quakeCard(zone), eventsCard(ctx.events || [])];
    box.replaceChildren(
      el("div", { className: "panel__head" },
        el("h2", { text: `Country profile · ${zone.name}` }),
        el("p", { className: "panel__note", text: "The context behind the score. Only the five perils above go into the score." })),
      el("div", { className: "profile-grid" }, cards));
  }

  function informCard(zone, inform) {
    const card = el("article", { className: "pcard" }, el("h3", { text: "INFORM Risk 2026" }));
    if (!inform) return card.appendChild(el("p", { className: "muted", text: "No INFORM figures for this country." })) && card;
    const row = (label, value) => {
      const bar = el("i");
      bar.style.width = `${value * 10}%`;
      return el("div", { className: "weight-row" }, el("span", { text: label }),
        el("div", { className: "mini-bar", attrs: { "aria-hidden": "true" } }, bar), el("span", { className: "num", text: value.toFixed(1) }));
    };
    const check = zone.inform_check;
    card.append(
      el("p", { className: "pcard__big" }, inform.risk.toFixed(1), el("small", { text: "overall risk, out of 10" })),
      row("Hazard & exposure", inform.hazard),
      row("Vulnerability", inform.vulnerability),
      row("Lack of coping capacity", inform.coping),
      check ? el("p", { className: check.matches ? "pcard__check" : "pcard__check pcard__check--bad",
        text: `${check.matches ? "✓" : "⚠"} Recalculated: ∛(${inform.hazard} × ${inform.vulnerability} × ${inform.coping}) = ${check.calculated.toFixed(1)}${check.matches ? ", matching the published score." : `, but INFORM publishes ${check.published}.`}` }) : null);
    return card;
  }

  function hazardCard(levels) {
    const card = el("article", { className: "pcard" }, el("h3", { text: "ThinkHazard! levels" }));
    if (!levels.length) return card.appendChild(el("p", { className: "muted", text: "No ThinkHazard levels for this country." })) && card;
    const high = levels.filter((l) => l.level === "High").map((l) => l.hazard);
    if (high.length) card.append(el("p", { className: "pcard__lead", text: `Rated high: ${high.join(", ")}.` }));
    const sorted = [...levels].sort((a, b) => LEVEL_ORDER.indexOf(a.level) - LEVEL_ORDER.indexOf(b.level));
    card.append(el("ul", { className: "levels" }, sorted.map((l) =>
      el("li", {}, el("span", { text: l.hazard }), el("span", { className: levelClass(l.level), text: l.level === "No Data" ? "No data" : l.level })))));
    return card;
  }

  function quakeCard(zone) {
    const card = el("article", { className: "pcard" }, el("h3", { text: "Earthquakes nearby (USGS)" }));
    const q = zone.earthquakes;
    if (!q) return card.appendChild(el("p", { className: "muted", text: "The earthquake list isn't available." })) && card;
    const place = zone.capital || zone.name;
    card.append(el("p", { className: "pcard__big" }, String(q.within_radius),
      el("small", { text: `earthquakes of magnitude 5+ within ${q.radius_km} km of ${place} in the last 10 years` })));
    if (q.nearest) {
      card.append(el("p", {}, "Nearest: ",
        safeLink(q.nearest.url, `M${q.nearest.magnitude.toFixed(1)}, ${q.nearest.place}`),
        `, ${q.nearest.distance_km} km from ${place}, on ${longDate(q.nearest.time)}.`));
    }
    card.append(el("p", { className: "muted", text: "Most epicentres near the Gulf are in southern Iran, across the water. They are the purple dots on the map." }));
    return card;
  }

  function eventsCard(events) {
    const card = el("article", { className: "pcard" }, el("h3", { text: "Disaster alerts since 2015 (GDACS)" }));
    if (!events.length) {
      card.append(el("p", { className: "pcard__big" }, "0", el("small", { text: "orange or red alerts" })),
        el("p", { className: "muted", text: "No flood, cyclone or earthquake alert at orange or red level listed this country. Smaller events don't reach this list." }));
      return card;
    }
    card.append(el("p", { className: "pcard__big" }, String(events.length), el("small", { text: `orange or red alert${events.length === 1 ? "" : "s"}` })),
      el("ul", { className: "events" }, events.map((e) =>
        el("li", {}, el("span", { className: `level level--${e.alert.toLowerCase() === "red" ? "high" : "medium"}`, text: e.alert || "Alert" }), " ",
          safeLink(e.url, e.name), el("span", { className: "muted", text: ` · ${longDate(e.from)}` })))));
    return card;
  }

  // ---------------------------------------------------------------- filters
  function setCategory(category) {
    state.filters.category = category;
    document.querySelectorAll(".segmented button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.category === category)));
    loadZones(true);
  }

  function resetFilterControls() {
    state.filters = { category: "all", q: "", sort: "" };
    $("search").value = "";
    $("sort").value = "";
    document.querySelectorAll(".segmented button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.category === "all")));
  }

  document.querySelectorAll(".segmented button").forEach((button) => {
    button.addEventListener("click", () => setCategory(button.dataset.category));
  });

  let searchTimer;
  $("search").addEventListener("input", (event) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { state.filters.q = event.target.value; loadZones(true); }, 200);
  });

  $("sort").addEventListener("change", (event) => { state.filters.sort = event.target.value; loadZones(false); });
  $("reset").addEventListener("click", () => { resetFilterControls(); loadZones(true); });

  // ---------------------------------------------------------- try the engine
  function buildTryForm() {
    const fields = state.model.indicators.map((ind) =>
      el("div", { className: "try__field" },
        el("label", { text: ind.label, attrs: { for: `try-${ind.key}` } }),
        el("input", { attrs: { id: `try-${ind.key}`, name: ind.key, type: "number", min: "0", max: "100", step: "any", inputmode: "decimal", "aria-describedby": `try-${ind.key}-error` } }),
        el("span", { className: "try__error", attrs: { id: `try-${ind.key}-error` } })));
    $("try-fields").replaceChildren(...fields);
  }

  $("try-copy").addEventListener("click", () => {
    const zone = selectedZone();
    if (!zone) return;
    state.model.indicators.forEach((ind) => { $(`try-${ind.key}`).value = zone.indicators[ind.key]; });
  });

  $("try-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = {};
    state.model.indicators.forEach((ind) => {
      const input = $(`try-${ind.key}`);
      values[ind.key] = input.value; // sent as typed; Python does the checking
      input.removeAttribute("aria-invalid");
      $(`try-${ind.key}-error`).textContent = "";
    });

    const out = $("try-result");
    try {
      const { result } = await RiskApi.scoreValues(values);
      out.replaceChildren(
        el("div", { className: "score-row" }, el("p", { className: "score" }, fmt(result.score), el("small", { text: " / 100" })), badge(result.category)),
        el("p", { text: result.explanation }),
        el("p", { className: "muted", text: "Points: " + state.model.indicators.map((i) => `${i.label} ${fmt(result.contributions[i.key])}`).join(" · ") }));
    } catch (error) {
      const fields = (error.body && error.body.fields) || {};
      Object.entries(fields).forEach(([key, message]) => {
        const input = $(`try-${key}`);
        if (input) { input.setAttribute("aria-invalid", "true"); $(`try-${key}-error`).textContent = message; }
      });
      out.replaceChildren(el("p", { className: "try__error", text: error.message }));
      const firstBad = document.querySelector('.try__field input[aria-invalid="true"]');
      if (firstBad) firstBad.focus();
    }
  });

  // ------------------------------------------------------------------- go
  RiskMapView.init({ container: $("map"), statusEl: $("map-status"), onSelect: select });
  $("toggle-quakes").addEventListener("change", (event) => RiskMapView.showEarthquakes(event.target.checked));
  RiskCharts.init({ onSelectZone: select, onSelectCategory: setCategory });
  const resizeWatcher = new ResizeObserver(() => RiskMapView.resize());
  resizeWatcher.observe($("map"));
  start();
})();
