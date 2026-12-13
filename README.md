# RiskMap

An interactive dashboard that shows how an insurer could organise and visualise environmental risk across different areas. Each area gets a risk score built from five environmental factors, shown on a map, in charts and with a plain-English explanation of where the score comes from.

This is a portfolio prototype. Every zone, coordinate and value is fictional, and the scoring weights are illustrative choices, not scientifically validated. Nothing here is a real environmental prediction, an insurance assessment or a description of the real places under the map markers.

## What it does

- Scores eight fictional demonstration zones from five simulated indicators: rainfall intensity, flood exposure, wind intensity, temperature anomaly and coastal exposure.
- Shows the zones on a map with a different marker shape and colour for low, moderate and high risk. Clicking a marker opens the zone's details.
- Explains every score: the points each factor adds, and a sentence such as "Flood exposure contributes the largest share of its calculated score", written from the numbers rather than typed in by hand.
- Dashboard figures (zone counts per category, average score, highest-risk zone, indicator averages and ranges) are all calculated from the data.
- Four charts: scores by zone, zones per category, the selected zone's indicator profile, and how much each factor adds to its score.
- Filter by category, search by name or ID, and sort by score or name. The map, charts, list and details always stay in step.
- A "Try the engine" form where you can type your own values and have them validated and scored by the Python engine.
- Works on phones and desktops.

## How the score works

Each indicator is a value from 0 to 100. The score is a weighted sum:

```
Risk score = rainfall x 0.25 + flood exposure x 0.30 + wind x 0.15
           + temperature anomaly x 0.10 + coastal exposure x 0.20
```

The weights add up to 1.0, so the score is also between 0 and 100. Below 35 is Low, 35 to under 65 is Moderate, and 65 or more is High. The weights and thresholds live in `data/model_config.json` and can be changed without touching the code; the app checks they are valid when it loads them.

The calculation runs in Python (`risk_calculator.py`), separately from the web code, so it can be tested on its own. Missing values, values outside 0 to 100, text that isn't a number and weights that don't add up to 1.0 are all rejected with a clear message.

## Built with

Python and Flask on the server, the data in JSON files, and plain HTML, CSS and JavaScript in the browser. Charts use Chart.js and the map uses Leaflet with OpenStreetMap tiles. Both libraries are included in the project, so the app doesn't depend on an outside website to load them. No API keys or paid services.

## Running it locally

You need Python 3.10 or newer and Git.

```bash
git clone https://github.com/WafferStick/RiskMap.git
```

```bash
cd RiskMap
```

Create a virtual environment and install the packages. On Windows (PowerShell):

```bash
py -m venv .venv
```

```bash
.venv\Scripts\Activate.ps1
```

On macOS or Linux:

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

Then, on any system:

```bash
pip install -r requirements.txt
```

```bash
python app.py
```

Open http://127.0.0.1:5000 in your browser and press Ctrl + C in the terminal to stop the server.

The map background needs an internet connection. Without one, the page says so and the markers still work.

Optional settings, as environment variables:

- `RISKMAP_ZONES_PATH` and `RISKMAP_MODEL_PATH` point the app at different data files.
- `RISKMAP_DEBUG=1` turns on Flask's debug mode. Only for development.

## Tests

```bash
python -m pytest
```

There are 66 tests covering the score calculation, category boundaries, the weights adding up to 1.0, invalid and missing values, missing or broken data files, the dashboard figures, filtering, sorting, searching, selecting a zone and every API route. Each test runs on its own temporary copy of the data.

## Project structure

- `app.py` handles the web side: the page and the JSON routes.
- `risk_calculator.py` is the scoring engine.
- `data_loader.py` reads and checks the JSON files.
- `analysis.py` covers dashboard statistics, filtering and sorting.
- `data/` holds the zone dataset and the model settings.
- `templates/` and `static/` hold the page, styles, scripts and the bundled Chart.js and Leaflet.
- `tests/` holds the test suite.

## The JSON API

- `GET /api/zones` returns all scored zones. Add `category` (low, moderate, high), `q` (search text) and `sort` (score_desc, score_asc, name) to filter.
- `GET /api/zones/<id>` returns one zone.
- `GET /api/summary` returns the dashboard figures.
- `GET /api/model` returns the weights, thresholds and indicator names.
- `POST /api/score` scores a set of values sent as JSON.

If a data file is missing or invalid, the API answers with an error message and status 503 instead of showing numbers it can't trust. Zones with invalid values are left out and listed as a warning on the dashboard.

## Credits

Chart.js (MIT licence) and Leaflet (BSD-2-Clause licence) are bundled in `static/vendor` with their licence files. Map data © OpenStreetMap contributors.
