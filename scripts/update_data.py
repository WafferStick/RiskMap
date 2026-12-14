"""
update_data.py - Download the real data RiskMap uses and rebuild its data files.

Run it from the project folder when you want fresher numbers:

    python scripts/update_data.py

It needs an internet connection. The website itself never downloads anything:
it only reads the files this script writes, so it keeps working offline and
on hosts that block outside websites (such as a free PythonAnywhere account).

Sources (all free, no account or API key):
  - INFORM Risk Index 2026 (European Commission Joint Research Centre)
  - ThinkHazard! (GFDRR, World Bank)
  - USGS Earthquake Catalog (United States Geological Survey)
  - GDACS (Global Disaster Alert and Coordination System, UN and EU)
  - Natural Earth (country outlines)

The script only uses Python's standard library, so there is nothing extra to
install. The functions that reshape the downloaded data are kept separate from
the downloading, so the tests can check them without the internet.
"""

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
DATA = PROJECT / "data"
SHAPES_FILE = PROJECT / "static" / "data" / "gulf_countries.geojson"

# The six Gulf Cooperation Council countries. Qatar comes first because it's
# the focus of the dashboard (the first country is selected when it opens).
# thinkhazard is ThinkHazard's own code for the country (from its search).
COUNTRIES = [
    {"iso3": "QAT", "name": "Qatar", "thinkhazard": 201, "capital": "Doha", "lat": 25.286, "lng": 51.533},
    {"iso3": "ARE", "name": "United Arab Emirates", "thinkhazard": 255, "capital": "Abu Dhabi", "lat": 24.453, "lng": 54.377},
    {"iso3": "SAU", "name": "Saudi Arabia", "thinkhazard": 215, "capital": "Riyadh", "lat": 24.713, "lng": 46.675},
    {"iso3": "OMN", "name": "Oman", "thinkhazard": 187, "capital": "Muscat", "lat": 23.588, "lng": 58.383},
    {"iso3": "KWT", "name": "Kuwait", "thinkhazard": 137, "capital": "Kuwait City", "lat": 29.376, "lng": 47.977},
    {"iso3": "BHR", "name": "Bahrain", "thinkhazard": 21, "capital": "Manama", "lat": 26.228, "lng": 50.586},
]
ISO3 = [country["iso3"] for country in COUNTRIES]

# INFORM 2026 is "workflow" 505 in the INFORM API (found with
# /workflows/GetByWorkflowGroup/INFORM2026).
INFORM_API = "https://drmkc.jrc.ec.europa.eu/inform-index/API/InformAPI/countries/Scores/"
INFORM_WORKFLOW = 505
INFORM_EDITION = "INFORM Risk 2026"

# Which INFORM indicator feeds each RiskMap peril. INFORM scores are 0-10;
# RiskMap multiplies them by 10 to get its 0-100 scale.
PERIL_SOURCES = {
    "coastal_flood": "HA.NAT.CFL",
    "river_flood": "HA.NAT.FL",
    "tropical_cyclone": "HA.NAT.TC",
    "earthquake": "HA.NAT.EQ",
    "tsunami": "HA.NAT.TS",
}
# The headline INFORM figures shown as context (not used in RiskMap's score).
INFORM_CONTEXT = {
    "risk": "INFORM",
    "hazard": "HA",
    "vulnerability": "VU",
    "coping": "CC",
    "natural_hazard": "HA.NAT",
    "drought": "HA.NAT.DR",
}

THINKHAZARD_REPORT = "https://thinkhazard.org/en/report/{code}.json"

USGS_QUERY = "https://earthquake.usgs.gov/fdsnws/event/1/query"
# A box around the Gulf and southern Iran, magnitude 5 or more, last 10 years.
USGS_AREA = {"minlatitude": 16, "maxlatitude": 32, "minlongitude": 44, "maxlongitude": 60}
USGS_MIN_MAGNITUDE = 5
USGS_YEARS = 10

GDACS_SEARCH = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH"
GDACS_FROM_YEAR = 2015

NATURAL_EARTH = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
                 "geojson/ne_50m_admin_0_countries.geojson")

SOURCES = [
    {"id": "inform", "name": INFORM_EDITION, "publisher": "European Commission, Joint Research Centre",
     "url": "https://drmkc.jrc.ec.europa.eu/inform-index",
     "used_for": "The five peril values in the score, and the INFORM risk, hazard, vulnerability and coping figures."},
    {"id": "thinkhazard", "name": "ThinkHazard!", "publisher": "GFDRR, World Bank",
     "url": "https://thinkhazard.org",
     "used_for": "Hazard levels for 11 hazards, including extreme heat and water scarcity."},
    {"id": "usgs", "name": "USGS Earthquake Catalog", "publisher": "United States Geological Survey",
     "url": "https://earthquake.usgs.gov/earthquakes/search/",
     "used_for": f"Earthquakes of magnitude {USGS_MIN_MAGNITUDE} or more near the Gulf in the last {USGS_YEARS} years."},
    {"id": "gdacs", "name": "GDACS", "publisher": "United Nations and European Commission",
     "url": "https://www.gdacs.org",
     "used_for": f"Orange and red disaster alerts (floods, cyclones, earthquakes) since {GDACS_FROM_YEAR}."},
    {"id": "naturalearth", "name": "Natural Earth", "publisher": "Natural Earth (public domain)",
     "url": "https://www.naturalearthdata.com",
     "used_for": "Country outlines on the map."},
]

THINKHAZARD_LEVELS = ["Very low", "Low", "Medium", "High", "No Data"]


# ---------------------------------------------------------------------------
# Downloading (with retries: some of these services refuse bursts of requests)
# ---------------------------------------------------------------------------
def fetch_json(url, params=None, attempts=6):
    if params:
        url = url + "?" + urllib.parse.urlencode(params, safe=";,")
    request = urllib.request.Request(url, headers={"User-Agent": "RiskMap-data-update/2.0", "Accept": "application/json"})
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                if response.status == 204:      # "no content": an empty result
                    return None
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            if attempt == attempts:
                raise RuntimeError(f"Couldn't download {url}: {error}") from None
            wait = 3 * attempt
            print(f"  retrying in {wait}s ({error})", flush=True)
            time.sleep(wait)


# ---------------------------------------------------------------------------
# Reshaping (pure functions: easy to test)
# ---------------------------------------------------------------------------
def index_inform_scores(rows):
    """Turn INFORM's list of rows into {iso3: {indicator: score}}."""
    table = {}
    for row in rows:
        table.setdefault(row["Iso3"], {})[row["IndicatorId"]] = row["IndicatorScore"]
    return table


def perils_from_inform(scores):
    """The five RiskMap perils (0-100) from one country's INFORM scores (0-10)."""
    return {key: round(scores[indicator] * 10, 1) for key, indicator in PERIL_SOURCES.items()}


def inform_context(scores):
    return {key: scores[indicator] for key, indicator in INFORM_CONTEXT.items()}


def thinkhazard_levels(report):
    """[{hazard, level}] from a ThinkHazard report, in ThinkHazard's order."""
    levels = []
    for item in report:
        level = item["hazardlevel"]["title"]
        if level not in THINKHAZARD_LEVELS:
            raise ValueError(f"Unexpected ThinkHazard level: {level!r}")
        levels.append({"hazard": item["hazardtype"]["hazardtype"], "level": level})
    return levels


def simplify_earthquakes(geojson):
    """Keep only what the map needs from a USGS GeoJSON feed."""
    quakes = []
    for feature in geojson["features"]:
        props = feature["properties"]
        lng, lat, depth = feature["geometry"]["coordinates"][:3]
        quakes.append({
            "id": feature["id"],
            "magnitude": props["mag"],
            "place": props["place"],
            "time": datetime.fromtimestamp(props["time"] / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "lat": round(lat, 3),
            "lng": round(lng, 3),
            "depth_km": round(depth, 1) if depth is not None else None,
            "url": props.get("url"),
        })
    quakes.sort(key=lambda quake: quake["time"], reverse=True)
    return quakes


def gulf_events(features):
    """GDACS events that list at least one Gulf country, keyed by event id."""
    events = {}
    for feature in features:
        props = feature["properties"]
        countries = set((props.get("iso3") or "").split(";"))
        for affected in props.get("affectedcountries") or []:
            if isinstance(affected, dict):
                countries.add(affected.get("iso3"))
        gulf = sorted(countries & set(ISO3))
        if gulf:
            events[props["eventid"]] = {
                "type": {"TC": "Tropical cyclone", "FL": "Flood", "EQ": "Earthquake"}.get(props["eventtype"], props["eventtype"]),
                "alert": props["alertlevel"],
                "name": props["name"],
                "from": props["fromdate"][:10],
                "to": props["todate"][:10],
                "countries": gulf,
                "url": (props.get("url") or {}).get("report"),
            }
    return events


def gulf_shapes(geojson):
    """The six countries' outlines from Natural Earth, with coordinates rounded."""
    def rounded(coords):
        if isinstance(coords[0], (int, float)):
            return [round(coords[0], 3), round(coords[1], 3)]
        return [rounded(part) for part in coords]

    features = []
    for feature in geojson["features"]:
        props = feature["properties"]
        iso3 = props.get("ISO_A3") if props.get("ISO_A3") not in (None, "-99") else props.get("ADM0_A3")
        if iso3 in ISO3:
            features.append({"type": "Feature", "properties": {"iso3": iso3, "name": props["NAME"]},
                             "geometry": {"type": feature["geometry"]["type"],
                                          "coordinates": rounded(feature["geometry"]["coordinates"])}})
    return {"type": "FeatureCollection", "features": features}


def build_zones(inform_table, hazard_levels, events, retrieved):
    zones = []
    for country in COUNTRIES:
        scores = inform_table[country["iso3"]]
        zones.append({
            "id": country["iso3"],
            "name": country["name"],
            "location": {"lat": country["lat"], "lng": country["lng"]},
            "capital": country["capital"],
            "description": f"Map point: {country['capital']}, the capital.",
            "indicators": perils_from_inform(scores),
            "context": {
                "inform": inform_context(scores),
                "thinkhazard": hazard_levels[country["iso3"]],
                "events": sorted((event for event in events.values() if country["iso3"] in event["countries"]),
                                 key=lambda event: event["from"], reverse=True),
            },
        })
    return {
        "dataset": {
            "name": "RiskMap Gulf natural-hazard data",
            "version": 2,
            "simulated": False,
            "retrieved": retrieved,
            "notice": ("The hazard figures are real, from the sources listed. The way RiskMap combines them "
                       "into one score is an illustrative choice, not an insurance pricing model."),
            "sources": SOURCES,
        },
        "zones": zones,
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    today = date.today()
    retrieved = today.isoformat()

    print("INFORM ...", flush=True)
    wanted = ",".join(sorted(set(PERIL_SOURCES.values()) | set(INFORM_CONTEXT.values())))
    rows = fetch_json(INFORM_API, {"WorkflowId": INFORM_WORKFLOW, "IndicatorId": wanted})
    inform_table = index_inform_scores(rows)
    missing = [iso for iso in ISO3 if iso not in inform_table]
    if missing:
        raise RuntimeError(f"INFORM has no scores for {missing}")

    print("ThinkHazard ...", flush=True)
    hazard_levels = {}
    for country in COUNTRIES:
        report = fetch_json(THINKHAZARD_REPORT.format(code=country["thinkhazard"]))
        hazard_levels[country["iso3"]] = thinkhazard_levels(report)
        time.sleep(2)   # be gentle: ThinkHazard refuses bursts of requests

    print("GDACS ...", flush=True)
    events = {}
    for year in range(GDACS_FROM_YEAR, today.year + 1):
        page = 1
        while True:
            data = fetch_json(GDACS_SEARCH, {"eventlist": "TC;FL;EQ", "alertlevel": "Orange;Red",
                                             "fromDate": f"{year}-01-01", "toDate": f"{year}-12-31",
                                             "pageNumber": page})
            features = (data or {}).get("features", [])
            events.update(gulf_events(features))
            if len(features) < 100:   # GDACS sends at most 100 events per page
                break
            page += 1

    print("USGS ...", flush=True)
    quake_params = dict(USGS_AREA, format="geojson", minmagnitude=USGS_MIN_MAGNITUDE,
                        starttime=today.replace(year=today.year - USGS_YEARS).isoformat(),
                        endtime=retrieved, orderby="time")
    quakes = simplify_earthquakes(fetch_json(USGS_QUERY, quake_params))

    print("Natural Earth ...", flush=True)
    shapes = gulf_shapes(fetch_json(NATURAL_EARTH))
    if len(shapes["features"]) != len(COUNTRIES):
        raise RuntimeError("Natural Earth didn't have all six country outlines.")

    zones = build_zones(inform_table, hazard_levels, events, retrieved)
    (DATA / "zones.json").write_text(json.dumps(zones, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    earthquakes = {
        "retrieved": retrieved,
        "source": "usgs",
        "query": {**USGS_AREA, "min_magnitude": USGS_MIN_MAGNITUDE, "from": quake_params["starttime"], "to": retrieved},
        "earthquakes": quakes,
    }
    (DATA / "earthquakes.json").write_text(json.dumps(earthquakes, indent=1) + "\n", encoding="utf-8")
    SHAPES_FILE.parent.mkdir(parents=True, exist_ok=True)
    SHAPES_FILE.write_text(json.dumps(shapes, separators=(",", ":")) + "\n", encoding="utf-8")

    print(f"Done: {len(zones['zones'])} countries, {len(quakes)} earthquakes, {len(events)} GDACS alerts.")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        print(f"Stopped: {error}", file=sys.stderr)
        sys.exit(1)
