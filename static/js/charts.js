/* charts.js: the four Chart.js charts.
   Each chart is created once, then its data is swapped and chart.update() redraws it. */

const RiskCharts = (() => {
  const COLOURS = { Low: "#34d399", Moderate: "#fbbf24", High: "#f87171" };
  const CYAN = "#22d3ee";
  const BLUE = "#3b82f6";
  const GRID = "rgba(143, 161, 189, 0.16)";
  const charts = {};
  let available = typeof Chart !== "undefined";

  // Shorter labels: "Demo Zone B · Harbour Flats" -> "Harbour Flats" (country names have no "·", so they stay whole)
  const shortName = (name) => name.split("·").pop().trim();

  // Draws dashed vertical lines at the category thresholds on the score chart.
  const thresholdLines = {
    id: "thresholdLines",
    afterDatasetsDraw(chart, args, options) {
      const xScale = chart.scales.x;
      const { top, bottom } = chart.chartArea;
      const ctx = chart.ctx;
      (options.values || []).forEach(({ value, colour }) => {
        const x = xScale.getPixelForValue(value);
        ctx.save();
        ctx.strokeStyle = colour;
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(x, top);
        ctx.lineTo(x, bottom);
        ctx.stroke();
        ctx.restore();
      });
    },
  };

  function init({ onSelectZone, onSelectCategory }) {
    if (!available) {
      document.querySelectorAll(".chart").forEach((box) => {
        box.textContent = "";
        const p = document.createElement("p");
        p.className = "chart-fallback";
        p.textContent = "The chart library couldn't load. The same figures are shown in the country list and details.";
        box.appendChild(p);
      });
      return;
    }

    Chart.defaults.color = "#8fa1bd";
    Chart.defaults.borderColor = GRID;
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.plugins.tooltip.backgroundColor = "#0c1526";
    Chart.defaults.plugins.tooltip.borderColor = "#22314d";
    Chart.defaults.plugins.tooltip.borderWidth = 1;
    Chart.defaults.plugins.tooltip.padding = 10;
    Chart.defaults.maintainAspectRatio = false;

    // 1. Bar chart: risk score per zone
    charts.scores = new Chart(document.getElementById("chart-scores"), {
      type: "bar",
      data: { labels: [], datasets: [{ label: "Peril score", data: [], backgroundColor: [], borderColor: [], borderWidth: [], borderRadius: 6 }] },
      options: {
        indexAxis: "y",
        scales: {
          x: { min: 0, max: 100, title: { display: true, text: "Peril score (0–100)" } },
          y: { grid: { display: false }, ticks: { color: "#e7edf7" } },
        },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (item) => ` Score ${item.raw} · ${item.chart.$zones[item.dataIndex].category}` } },
          thresholdLines: { values: [] },
        },
        onClick: (event, elements, chart) => {
          if (elements.length) onSelectZone(chart.$zones[elements[0].index].id);
        },
        onHover: (event, elements) => { event.native.target.style.cursor = elements.length ? "pointer" : "default"; },
      },
      plugins: [thresholdLines],
    });

    // 2. Doughnut: how many zones in each category
    charts.categories = new Chart(document.getElementById("chart-categories"), {
      type: "doughnut",
      data: {
        labels: ["Low", "Moderate", "High"],
        datasets: [{ label: "Countries", data: [0, 0, 0], backgroundColor: [COLOURS.Low, COLOURS.Moderate, COLOURS.High], borderColor: "#101a2c", borderWidth: 3 }],
      },
      options: {
        cutout: "62%",
        plugins: {
          legend: { position: "bottom", labels: { color: "#e7edf7", usePointStyle: true, padding: 16 } },
          tooltip: { callbacks: { label: (item) => ` ${item.raw} countr${item.raw === 1 ? "y" : "ies"}` } },
        },
        onClick: (event, elements, chart) => {
          if (elements.length) onSelectCategory(chart.data.labels[elements[0].index].toLowerCase());
        },
      },
    });

    // 3. Radar: the selected zone's five indicators
    charts.radar = new Chart(document.getElementById("chart-radar"), {
      type: "radar",
      data: { labels: [], datasets: [
        { label: "Selected country", data: [], borderColor: CYAN, backgroundColor: "rgba(34, 211, 238, 0.18)", pointBackgroundColor: CYAN, borderWidth: 2 },
        { label: "Gulf average", data: [], borderColor: BLUE, backgroundColor: "rgba(59, 130, 246, 0.05)", borderDash: [5, 4], pointRadius: 2, borderWidth: 1.5 },
      ] },
      options: {
        layout: { padding: 4 },
        scales: { r: { min: 0, max: 100, ticks: { stepSize: 25, backdropColor: "transparent" }, grid: { color: GRID }, angleLines: { color: GRID }, pointLabels: { color: "#e7edf7", font: { size: 12 } } } },
        plugins: { legend: { position: "bottom", labels: { color: "#e7edf7", usePointStyle: true } }, tooltip: { callbacks: { label: (item) => ` ${item.dataset.label}: ${item.raw}` } } },
      },
    });

    // 4. Contributions: points each factor adds, against the most it could add
    charts.contrib = new Chart(document.getElementById("chart-contrib"), {
      type: "bar",
      data: { labels: [], datasets: [
        { label: "Points added", data: [], backgroundColor: CYAN, borderRadius: 4, grouped: false, order: 1, barPercentage: 0.55 },
        { label: "Maximum possible (value 100)", data: [], backgroundColor: "rgba(143, 161, 189, 0.18)", borderRadius: 4, grouped: false, order: 2, barPercentage: 0.8 },
      ] },
      options: {
        indexAxis: "y",
        scales: { x: { min: 0, title: { display: true, text: "Points of the risk score" } }, y: { grid: { display: false }, ticks: { color: "#e7edf7" } } },
        plugins: {
          legend: { position: "bottom", labels: { color: "#e7edf7", usePointStyle: true } },
          tooltip: { callbacks: { label: (item) => {
            const d = item.chart.$details;
            if (!d) return "";
            if (item.datasetIndex === 1) return ` Most this factor can add: ${item.raw} points`;
            const i = item.dataIndex;
            return ` ${d.values[i]} × ${d.weights[i]} = ${item.raw} points`;
          } } },
        },
      },
    });
  }

  function updateScores(zones, selectedId, thresholds) {
    if (!available) return;
    const chart = charts.scores;
    chart.$zones = zones;
    chart.data.labels = zones.map((z) => `${z.id} ${shortName(z.name)}`);
    const ds = chart.data.datasets[0];
    ds.data = zones.map((z) => z.score);
    ds.backgroundColor = zones.map((z) => COLOURS[z.category] + (z.id === selectedId ? "" : "b3"));
    ds.borderColor = zones.map((z) => (z.id === selectedId ? CYAN : "transparent"));
    ds.borderWidth = zones.map((z) => (z.id === selectedId ? 2 : 0));
    chart.options.plugins.thresholdLines.values = [
      { value: thresholds.moderate_from, colour: COLOURS.Moderate },
      { value: thresholds.high_from, colour: COLOURS.High },
    ];
    chart.update();
  }

  function updateCategories(counts) {
    if (!available) return;
    charts.categories.data.datasets[0].data = [counts.Low, counts.Moderate, counts.High];
    charts.categories.update();
  }

  function updateSelected(zone, model, averages) {
    if (!available) return;
    const keys = model.indicators.map((i) => i.key);
    const labels = model.indicators.map((i) => i.label);

    charts.radar.data.labels = labels.map((label) => label.split(" ")); // one word per line, so labels fit on phones
    charts.radar.data.datasets[0].label = zone ? zone.name : "Selected country";
    charts.radar.data.datasets[0].data = zone ? keys.map((k) => zone.indicators[k]) : [];
    charts.radar.data.datasets[1].data = keys.map((k) => averages[k]);
    charts.radar.update();

    charts.contrib.data.labels = labels;
    charts.contrib.data.datasets[0].data = zone ? keys.map((k) => zone.contributions[k]) : [];
    charts.contrib.data.datasets[1].data = keys.map((k) => +(model.weights[k] * 100).toFixed(2));
    charts.contrib.$details = zone ? { values: keys.map((k) => zone.indicators[k]), weights: keys.map((k) => model.weights[k]) } : null;
    charts.contrib.update();
  }

  function resize() {
    Object.values(charts).forEach((chart) => chart.resize());
  }

  return { init, updateScores, updateCategories, updateSelected, resize, get available() { return available; } };
})();
