"""Tests for the real-data parts: the INFORM check, earthquake distances,
the context block, the earthquake file and the data update script."""

import importlib.util
import json

import pytest

from analysis import EARTHQUAKE_RADIUS_KM
from data_loader import DatasetError, load_earthquakes, load_zones
from geo import distance_km, earthquakes_near
from inform import check_published_score, inform_risk
from tests.conftest import PROJECT, make_zone

spec = importlib.util.spec_from_file_location("update_data", PROJECT / "scripts" / "update_data.py")
update_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update_data)


# INFORM formula -------------------------------------------------------------
def test_inform_formula_by_hand():
    # Qatar 2026: cube root of (2.3 x 1.0 x 1.3) = cube root of 2.99 = 1.44
    assert inform_risk(2.3, 1.0, 1.3) == 1.4
    assert inform_risk(0, 5, 5) == 0
    assert inform_risk(10, 10, 10) == 10


@pytest.mark.parametrize("bad", [-0.1, 10.1, "3", None, True])
def test_inform_formula_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        inform_risk(bad, 1, 1)


def test_every_published_inform_score_matches_the_formula(data_dir):
    """If this fails, the data was read wrongly or INFORM changed its method."""
    zones, _, _ = load_zones(data_dir / "zones.json")
    for zone in zones:
        check = check_published_score(zone["context"]["inform"])
        assert check["matches"], (zone["id"], check)


def test_a_wrong_published_score_is_caught():
    check = check_published_score({"risk": 3.0, "hazard": 2.3, "vulnerability": 1.0, "coping": 1.3})
    assert check == {"published": 3.0, "calculated": 1.4, "matches": False}


# Distances --------------------------------------------------------------------
def test_distance_doha_to_abu_dhabi():
    # About 301 km along the Earth's surface (great circle)
    assert distance_km(25.286, 51.533, 24.453, 54.377) == pytest.approx(301, abs=2)


def test_distance_is_zero_to_itself_and_symmetric():
    assert distance_km(25, 51, 25, 51) == 0
    assert distance_km(25, 51, 30, 48) == pytest.approx(distance_km(30, 48, 25, 51))


def test_earthquakes_near_counts_and_finds_the_nearest():
    doha = {"lat": 25.286, "lng": 51.533}
    quakes = [
        {"id": "far", "lat": 35.0, "lng": 51.5, "magnitude": 6},      # about 1,080 km north
        {"id": "near", "lat": 27.0, "lng": 52.0, "magnitude": 5},     # about 196 km
        {"id": "edge", "lat": 27.5, "lng": 52.5, "magnitude": 5.5},   # about 264 km
    ]
    facts = earthquakes_near(doha, quakes, 300)
    assert facts["nearest"]["id"] == "near"
    assert 180 < facts["nearest"]["distance_km"] < 210
    assert facts["within_radius"] == 2 and facts["radius_km"] == 300


def test_earthquakes_near_with_an_empty_list():
    assert earthquakes_near({"lat": 25, "lng": 51}, [], 300) == {"nearest": None, "within_radius": 0, "radius_km": 300}


# Context block ------------------------------------------------------------------
GOOD_CONTEXT = {
    "inform": {"risk": 1.4, "hazard": 2.3, "vulnerability": 1.0, "coping": 1.3},
    "thinkhazard": [{"hazard": "Coastal flood", "level": "High"}],
    "events": [{"type": "Tropical cyclone", "alert": "Red", "name": "TEST-1", "from": "2020-01-01",
                "to": "2020-01-03", "url": "https://example.org/report"}],
}


def test_a_zone_without_context_is_fine(data_dir, write_zones):
    write_zones({"zones": [make_zone("AAA")]})
    zones, problems, _ = load_zones(data_dir / "zones.json")
    assert problems == [] and zones[0]["context"] == {"inform": None, "thinkhazard": [], "events": []}


@pytest.mark.parametrize("change, message", [
    ({"inform": {"risk": 11, "hazard": 2, "vulnerability": 1, "coping": 1}}, "INFORM figures"),
    ({"inform": {"risk": 1, "hazard": 2}}, "INFORM figures"),
    ({"thinkhazard": [{"hazard": "Flood", "level": "Extreme"}]}, "Hazard levels"),
    ({"thinkhazard": "High"}, "Hazard levels"),
    ({"events": [{"name": "No date"}]}, "start date"),
])
def test_bad_context_is_reported(data_dir, write_zones, change, message):
    write_zones({"zones": [make_zone("AAA"), dict(make_zone("BBB"), context=dict(GOOD_CONTEXT, **change))]})
    zones, problems, _ = load_zones(data_dir / "zones.json")
    assert [z["id"] for z in zones] == ["AAA"]
    assert message in problems[0]["errors"][0]


def test_only_web_links_are_kept_in_events(data_dir, write_zones):
    events = [dict(GOOD_CONTEXT["events"][0], url="javascript:alert(1)"),
              dict(GOOD_CONTEXT["events"][0], name="TEST-2", url="http://example.org")]
    write_zones({"zones": [dict(make_zone("AAA"), context=dict(GOOD_CONTEXT, events=events))]})
    zones, _, _ = load_zones(data_dir / "zones.json")
    assert [e["url"] for e in zones[0]["context"]["events"]] == [None, None]


# Earthquake file -----------------------------------------------------------------
def write_quakes(data_dir, quakes):
    path = data_dir / "earthquakes.json"
    path.write_text(json.dumps({"retrieved": "2026-01-01", "query": {}, "earthquakes": quakes}), encoding="utf-8")
    return path


def test_real_earthquake_file_loads(data_dir):
    quakes, info = load_earthquakes(data_dir / "earthquakes.json")
    assert len(quakes) > 50 and info["skipped"] == 0
    assert all(q["magnitude"] >= 5 for q in quakes)
    assert all(q["url"] is None or q["url"].startswith("https://earthquake.usgs.gov/") for q in quakes)


def test_bad_earthquakes_are_skipped(data_dir):
    good = {"id": "a", "magnitude": 5.2, "lat": 27, "lng": 53, "time": "2026-01-01T00:00:00Z",
            "depth_km": 10, "url": "https://earthquake.usgs.gov/x"}
    path = write_quakes(data_dir, [
        good,
        dict(good, magnitude="big"),
        dict(good, lat=95),
        dict(good, time=None),
        "not an object",
        dict(good, id="b", url="javascript:alert(1)", depth_km=5000),
    ])
    quakes, info = load_earthquakes(path)
    assert [q["id"] for q in quakes] == ["a", "b"]
    assert info["skipped"] == 4
    assert quakes[1]["url"] is None and quakes[1]["depth_km"] is None


def test_earthquake_file_must_have_a_list(data_dir):
    (data_dir / "earthquakes.json").write_text('{"quakes": []}', encoding="utf-8")
    with pytest.raises(DatasetError, match='"earthquakes" list'):
        load_earthquakes(data_dir / "earthquakes.json")


# API ------------------------------------------------------------------------------
def test_api_earthquakes(client):
    data = client.get("/api/earthquakes").get_json()
    assert data["source"] == "USGS Earthquake Catalog"
    assert data["count"] == len(data["earthquakes"]) > 50
    assert data["query"]["min_magnitude"] == 5


def test_zones_carry_their_earthquake_facts_and_inform_check(client):
    qatar = client.get("/api/zones/QAT").get_json()["zone"]
    assert qatar["inform_check"]["matches"] is True
    facts = qatar["earthquakes"]
    assert facts["radius_km"] == EARTHQUAKE_RADIUS_KM
    assert facts["nearest"]["distance_km"] > 100      # no M5+ epicentre in Qatar itself
    assert "Iran" in facts["nearest"]["place"]
    assert {h["hazard"] for h in qatar["context"]["thinkhazard"]} >= {"Coastal flood", "Extreme heat"}


def test_missing_earthquake_file_does_not_break_the_scores(client, data_dir):
    (data_dir / "earthquakes.json").unlink()
    response = client.get("/api/earthquakes")
    assert response.status_code == 503 and "could not be found" in response.get_json()["error"]
    zones = client.get("/api/zones").get_json()["zones"]
    assert len(zones) == 6 and all(z["earthquakes"] is None for z in zones)


def test_map_outlines_are_served(client):
    response = client.get("/static/data/gulf_countries.geojson")
    shapes = json.loads(response.data)
    assert response.status_code == 200
    assert sorted(f["properties"]["iso3"] for f in shapes["features"]) == ["ARE", "BHR", "KWT", "OMN", "QAT", "SAU"]


# Data update script (no network: small made-up inputs) -----------------------------
def test_index_and_perils_from_inform():
    rows = [{"Iso3": "QAT", "IndicatorId": indicator, "IndicatorScore": 3.5}
            for indicator in update_data.PERIL_SOURCES.values()]
    table = update_data.index_inform_scores(rows)
    assert update_data.perils_from_inform(table["QAT"]) == dict.fromkeys(update_data.PERIL_SOURCES, 35.0)


def test_thinkhazard_levels():
    report = [{"hazardtype": {"hazardtype": "Coastal flood"}, "hazardlevel": {"title": "High"}}]
    assert update_data.thinkhazard_levels(report) == [{"hazard": "Coastal flood", "level": "High"}]
    with pytest.raises(ValueError):
        update_data.thinkhazard_levels([{"hazardtype": {"hazardtype": "X"}, "hazardlevel": {"title": "Huge"}}])


def test_simplify_earthquakes_sorts_newest_first():
    def feature(event_id, ms):
        return {"id": event_id, "properties": {"mag": 5.1, "place": "Somewhere", "time": ms, "url": "https://x"},
                "geometry": {"coordinates": [52.12345, 27.98765, 10.04]}}
    quakes = update_data.simplify_earthquakes({"features": [feature("old", 0), feature("new", 86_400_000)]})
    assert [q["id"] for q in quakes] == ["new", "old"]
    assert quakes[1]["time"] == "1970-01-01T00:00:00Z"
    assert (quakes[0]["lat"], quakes[0]["lng"], quakes[0]["depth_km"]) == (27.988, 52.123, 10.0)


def test_gulf_events_keeps_only_gulf_countries():
    def feature(event_id, iso3):
        return {"properties": {"eventid": event_id, "eventtype": "TC", "alertlevel": "Red", "name": "TEST",
                               "fromdate": "2021-10-01T00:00:00", "todate": "2021-10-04T00:00:00",
                               "iso3": iso3, "url": {"report": "https://www.gdacs.org/report"}}}
    events = update_data.gulf_events([feature(1, "OMN;IRN"), feature(2, "IND")])
    assert list(events) == [1]
    assert events[1]["countries"] == ["OMN"] and events[1]["type"] == "Tropical cyclone"
    assert events[1]["from"] == "2021-10-01"


def test_gulf_shapes_picks_and_rounds():
    geojson = {"features": [
        {"properties": {"ISO_A3": "QAT", "NAME": "Qatar"},
         "geometry": {"type": "Polygon", "coordinates": [[[51.12345, 25.98765], [51.5, 25.5], [51.12345, 25.98765]]]}},
        {"properties": {"ISO_A3": "IRN", "NAME": "Iran"}, "geometry": {"type": "Polygon", "coordinates": []}},
    ]}
    shapes = update_data.gulf_shapes(geojson)
    assert [f["properties"]["iso3"] for f in shapes["features"]] == ["QAT"]
    assert shapes["features"][0]["geometry"]["coordinates"][0][0] == [51.123, 25.988]


def test_build_zones_output_loads_cleanly(tmp_path):
    table = {c["iso3"]: {**dict.fromkeys(update_data.PERIL_SOURCES.values(), 2.0),
                         **dict.fromkeys(update_data.INFORM_CONTEXT.values(), 2.0)}
             for c in update_data.COUNTRIES}
    levels = {c["iso3"]: [{"hazard": "Coastal flood", "level": "High"}] for c in update_data.COUNTRIES}
    data = update_data.build_zones(table, levels, {}, "2026-01-01")
    path = tmp_path / "zones.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    zones, problems, info = load_zones(path)
    assert problems == [] and len(zones) == 6 and zones[0]["id"] == "QAT"
    assert info["simulated"] is False and info["retrieved"] == "2026-01-01"
