# RiskMap

An interactive dashboard that compares natural-hazard exposure across the six Gulf countries, with Qatar first. Each country gets a peril score built from five real hazard figures, shown on a map, in charts and with a plain-English explanation of where the score comes from. Next to the score, a country profile shows more context from four public sources.

The hazard figures are real and dated. The way RiskMap combines them into one score (the weights and the Low, Moderate and High cut-offs) is an illustrative choice for a portfolio project. It is not an insurance pricing, underwriting or actuarial model, and country-level figures can't describe a single street or building.

## What it does

- Scores Qatar, the United Arab Emirates, Saudi Arabia, Oman, Kuwait and Bahrain on five natural perils: coastal flood, river flood, tropical cyclone, earthquake and tsunami.
- Draws the countries on a map, coloured by score, with a marker on each capital. An optional layer shows every magnitude 5+ earthquake near the Gulf in the last 10 years.
- Explains every score: the points each peril adds, and a sentence such as "Coastal flood contributes the largest share of its calculated score", written from the numbers rather than typed in by hand.
- A country profile with four cards:
  - **INFORM Risk 2026**: the overall risk, hazard, vulnerability and coping figures. RiskMap recalculates the published risk from the other three and shows whether they match, as a check that the data was read correctly.
  - **ThinkHazard! levels** for 11 hazards, including extreme heat and water scarcity, which the score leaves out.
  - **Earthquakes nearby**: how many M5+ earthquakes were within 300 km of the capital, and the nearest one.
  - **Disaster alerts**: orange and red GDACS alerts since 2015.
- Dashboard figures (countries per category, average score, highest score, peril averages and ranges) are all calculated from the data.
- Four charts: scores by country, countries per category, the selected country's peril profile, and how much each peril adds to its score.
- Filter by category, search by name or code, and sort by score or name. The map, charts, list and details stay in step.
- A "Try the engine" form where you can type your own values and have them validated and scored by the Python engine.
- A Sources section lists where every figure comes from and when it was downloaded.
- Works on phones and desktops.

## Where the data comes from

| Source | Publisher | Used for |
|---|---|---|
| [INFORM Risk 2026](https://drmkc.jrc.ec.europa.eu/inform-index) | European Commission, Joint Research Centre | The five peril values, and the INFORM risk, hazard, vulnerability and coping figures |
| [ThinkHazard!](https://thinkhazard.org) | GFDRR, World Bank | Hazard levels for 11 hazards |
| [USGS Earthquake Catalog](https://earthquake.usgs.gov/earthquakes/search/) | United States Geological Survey | Earthquakes of magnitude 5+ in the area around the Gulf, last 10 years |
| [GDACS](https://www.gdacs.org) | United Nations and European Commission | Orange and red disaster alerts since 2015 |
| [Natural Earth](https://www.naturalearthdata.com) | Natural Earth | Country outlines |

All five are free and need no account or API key. USGS data and Natural Earth are in the public domain. INFORM, ThinkHazard! and GDACS are free to use with credit to the source; read each source's own terms before using the data commercially.

What the data can and can't tell you:

- Everything is at country level. None of these sources publishes figures for districts inside Qatar.
- INFORM's peril values measure physical exposure: how likely a hazard is and how many people live in its path. They don't measure the value of buildings or cars.
- The files are a snapshot. The page shows the download date, and the numbers only change when you run the update script.
- Every M5+ earthquake in the current file is in Iran, across the water. The count for each country is about the area around its capital, not inside its borders.

## How the score works

Each peril value is INFORM's exposure score for that hazard (0 to 10) multiplied by 10, so it runs from 0 to 100. The score is a weighted sum:

```
Peril score = coastal flood x 0.30 + river flood x 0.25 + tropical cyclone x 0.20
            + earthquake x 0.15 + tsunami x 0.10
```

The weights add up to 1.0, so the score is also between 0 and 100. Below 20 is Low, 20 to under 35 is Moderate, and 35 or more is High. Floods get the most weight because coastal flooding is the highest natural peril for every Gulf country in INFORM, and floods damage both buildings and cars. The cut-offs are set for comparing Gulf countries with each other. With wider cut-offs, such as 35 and 65, five of the six would be Low, which wouldn't help tell them apart.

The weights and cut-offs live in `data/model_config.json` and can be changed without touching the code; the app checks they are valid when it loads them.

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

The map background needs an internet connection. Without one, the page says so and the country shapes and markers still work.

Optional settings, as environment variables:

- `RISKMAP_ZONES_PATH`, `RISKMAP_MODEL_PATH` and `RISKMAP_EARTHQUAKES_PATH` point the app at different data files.
- `RISKMAP_DEBUG=1` turns on Flask's debug mode. Only for development.

## Updating the data

The website never downloads anything itself. It only reads the files in `data/` and `static/data/`. To get fresher numbers, run this on a computer with an internet connection:

```bash
python scripts/update_data.py
```

It downloads from all five sources (it can take a few minutes, because it pauses between requests so the sources aren't overloaded), then rewrites `data/zones.json`, `data/earthquakes.json` and `static/data/gulf_countries.geojson`. It uses only Python's standard library. Run the tests afterwards, then commit and push the new files.

Run it on your own computer, not on the hosting server. Files written on a server like Render are lost at the next restart and never reach GitHub, so the live site would keep the old snapshot.

## Tests

```bash
python -m pytest
```

There are 98 tests. They cover the score calculation, category boundaries, the weights adding up to 1.0, invalid and missing values, missing or broken data files, the dashboard figures, filtering, sorting, searching, selecting a country and every API route. They also cover the real-data parts:

- the INFORM formula, checked against the published score for all six countries;
- the distance calculation and the nearby-earthquake counts;
- the checks on hazard levels, alerts and links (a link that isn't `https://` is dropped);
- skipping broken earthquake entries;
- the page still working when the earthquake file is missing;
- the update script's reshaping functions, with small made-up inputs and no internet.

Each test runs on its own temporary copy of the data.

## Project structure

- `app.py` handles the web side: the page and the JSON routes.
- `risk_calculator.py` is the scoring engine.
- `data_loader.py` reads and checks the JSON files.
- `analysis.py` covers dashboard statistics, filtering and sorting.
- `inform.py` recalculates the INFORM risk score.
- `geo.py` measures distances between places on the map.
- `scripts/update_data.py` downloads the data and rebuilds the data files.
- `data/` holds the country dataset, the earthquake list and the model settings. `static/data/` holds the country outlines.
- `templates/` and `static/` hold the page, styles, scripts and the bundled Chart.js and Leaflet.
- `tests/` holds the test suite.

## The JSON API

- `GET /api/zones` returns all six scored countries, with a `data` block saying where the figures come from and when they were downloaded. Add `category` (low, moderate, high), `q` (search text) and `sort` (score_desc, score_asc, name) to filter.
- `GET /api/zones/<id>` returns one country by its three-letter code, such as `QAT`.
- `GET /api/summary` returns the dashboard figures.
- `GET /api/model` returns the weights, thresholds and indicator names.
- `GET /api/earthquakes` returns the earthquake list.
- `POST /api/score` scores a set of values sent as JSON.

If a data file is missing or invalid, the API answers with an error message and status 503 instead of showing numbers it can't trust. A country with invalid values is left out and listed as a warning on the dashboard. If only the earthquake file is missing, the scores still work and the page says the earthquake layer couldn't load.

The routes are called `zones` because the app started with fictional zones. The name was kept so existing links keep working.

## Credits

Chart.js (MIT licence) and Leaflet (BSD-2-Clause licence) are bundled in `static/vendor` with their licence files. Map data © OpenStreetMap contributors. Hazard data from INFORM (European Commission JRC), ThinkHazard! (GFDRR), the USGS Earthquake Catalog and GDACS. Country outlines from Natural Earth.
