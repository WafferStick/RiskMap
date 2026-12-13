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
  const badge = (category) => el("span", { className: `badge badge--${category.toLowerCase()}`, text: `${category} risk` });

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
    showAlert(`${problems.length} zone${problems.length === 1 ? " was" : "s were"} left out because the data was invalid:`, "warn", null, list);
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
    buildTryForm();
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
      $("count").textContent = `Showing ${data.count} of ${data.total} zones`;
    } catch (error) {
      if (thisRequest !== zoneRequest) return;
      // Never leave old numbers on screen when new ones failed to load.
      state.zones = [];
      state.zonesFailed = true;
      $("count").textContent = "";
      showAlert(`Zones couldn't load: ${error.message}`, "error", () => loadZones(true));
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
      $("kpi-highest-sub").textContent = `${s.highest_zone.id} · score ${fmt(s.highest_zone.score)} (simulated)`;
    }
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
        el("p", { className: "ind-card__meta", text: `Range ${fmt(ind.min)}–${fmt(ind.max)} · highest in ${ind.highest_zone.id}` }),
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
      button.setAttribute("aria-label", `${zone.name}, simulated score ${fmt(zone.score)}, ${zone.category} risk`);
      button.addEventListener("click", () => select(zone.id));
      return el("li", {}, button);
    });
    $("zone-list").replaceChildren(...(items.length ? items : [el("li", { className: "empty", text: state.zonesFailed ? "Zones couldn't load." : "No zones match these filters." })]));
  }

  function renderSelection() {
    const zone = selectedZone();
    RiskCharts.updateScores(state.zones, state.selectedId, state.model.thresholds);
    const averages = Object.fromEntries(state.summary.summary.indicators.map((i) => [i.key, i.average]));
    RiskCharts.updateSelected(zone, state.model, averages);
    $("radar-title").textContent = zone ? `Indicator profile · ${zone.id}` : "Indicator profile";
    $("contrib-title").textContent = zone ? `What makes up ${zone.id}'s score` : "What makes up the score";

    if (!zone) {
      $("detail").replaceChildren(el("p", { className: "empty", text: "No zone selected. Change the filters or select Reset filters." }));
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
        el("th", { text: "Indicator" }), el("th", { className: "num", text: "Value" }),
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
        el("span", { text: "0" }), el("span", { text: "Simulated score" }), el("span", { text: "100" }))),
      el("p", { className: "explain", text: zone.explanation }),
      table,
    );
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
  RiskCharts.init({ onSelectZone: select, onSelectCategory: setCategory });
  const resizeWatcher = new ResizeObserver(() => RiskMapView.resize());
  resizeWatcher.observe($("map"));
  start();
})();
