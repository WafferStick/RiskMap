"""Tests for loading data, the dashboard figures, filtering and the JSON API."""

import json

import pytest

from analysis import assess_zones, dashboard_summary, filter_zones, find_zone
from data_loader import DatasetError, load_model_config, load_zones
from risk_calculator import DEFAULT_THRESHOLDS, DEFAULT_WEIGHTS, calculate_score, classify
from tests.conftest import make_zone


# 6. Missing dataset handling ----------------------------------------------
def test_missing_dataset_file(tmp_path):
    with pytest.raises(DatasetError, match="could not be found"):
        load_zones(tmp_path / "nowhere.json")


def test_invalid_json_reports_the_line(tmp_path):
    broken = tmp_path / "zones.json"
    broken.write_text('{"zones": [\n  {"id": "Z-1",,}\n]}', encoding="utf-8")
    with pytest.raises(DatasetError, match="not valid JSON .line 2"):
        load_zones(broken)


def test_dataset_without_zones_list(tmp_path):
    path = tmp_path / "zones.json"
    path.write_text('{"areas": []}', encoding="utf-8")
    with pytest.raises(DatasetError, match='"zones" list'):
        load_zones(path)


def test_invalid_zones_are_left_out_and_reported(data_dir, write_zones):
    write_zones({"zones": [
        make_zone("Z-1", "Good zone"),
        make_zone("Z-2", "Too wet", rainfall_intensity=140),
        {"id": "Z-3", "name": "No values", "location": {"lat": 25, "lng": 51}, "indicators": {}},
        make_zone("Z-1", "Duplicate id"),
        dict(make_zone("Z-5", "Bad place"), location={"lat": 200, "lng": 51}),
    ]})
    zones, problems, _ = load_zones(data_dir / "zones.json")
    assert [z["id"] for z in zones] == ["Z-1"]
    assert [p["id"] for p in problems] == ["Z-2", "Z-3", "Z-1", "Z-5"]
    assert "between 0 and 100" in problems[0]["errors"][0]


def test_dataset_with_no_valid_zones_is_rejected(data_dir, write_zones):
    write_zones({"zones": [make_zone("Z-1", "Bad", flood_exposure=-3)]})
    with pytest.raises(DatasetError, match="no valid zones"):
        load_zones(data_dir / "zones.json")


def test_broken_model_settings_are_rejected(data_dir):
    path = data_dir / "model_config.json"
    path.write_text(json.dumps({"weights": dict(DEFAULT_WEIGHTS, wind_intensity=0.9),
                                "thresholds": DEFAULT_THRESHOLDS}), encoding="utf-8")
    with pytest.raises(DatasetError, match="add up to 1.0"):
        load_model_config(path)


def test_real_dataset_is_all_valid_and_simulated(data_dir):
    zones, problems, info = load_zones(data_dir / "zones.json")
    assert len(zones) == 8 and problems == []
    assert info["simulated"] is True


# 8. Correct dashboard statistics -------------------------------------------
@pytest.fixture
def results(data_dir):
    zones, _, _ = load_zones(data_dir / "zones.json")
    return assess_zones(zones, DEFAULT_WEIGHTS, DEFAULT_THRESHOLDS)


def test_dashboard_figures_match_an_independent_calculation(data_dir, results):
    raw = json.loads((data_dir / "zones.json").read_text(encoding="utf-8"))["zones"]
    scores = {z["id"]: calculate_score(z["indicators"]) for z in raw}
    categories = [classify(s) for s in scores.values()]

    summary = dashboard_summary(results)
    assert summary["total_zones"] == len(raw)
    assert summary["counts"] == {c: categories.count(c) for c in ("Low", "Moderate", "High")}
    assert summary["average_score"] == round(sum(scores.values()) / len(scores), 1)
    assert summary["highest_zone"]["id"] == max(scores, key=scores.get)


def test_indicator_summaries(results):
    flood = next(i for i in dashboard_summary(results)["indicators"] if i["key"] == "flood_exposure")
    assert (flood["min"], flood["max"]) == (8, 88)
    assert flood["highest_zone"]["id"] == "Z-B"


def test_statistics_follow_the_data(data_dir, write_zones, client):
    write_zones({"zones": [make_zone("Z-1", "Hot", flood_exposure=100, coastal_exposure=100, rainfall_intensity=100),
                           make_zone("Z-2", "Calm", flood_exposure=0, coastal_exposure=0, rainfall_intensity=0)]})
    summary = client.get("/api/summary").get_json()["summary"]
    assert summary["total_zones"] == 2
    assert summary["counts"] == {"Low": 1, "Moderate": 0, "High": 1}
    assert summary["highest_zone"]["name"] == "Hot"


# 9. Filtering and sorting --------------------------------------------------
def test_filter_by_category(results):
    assert {z["category"] for z in filter_zones(results, category="HIGH")} == {"High"}
    assert len(filter_zones(results, category="all")) == 8


def test_search_matches_name_or_id(results):
    assert [z["id"] for z in filter_zones(results, query="lagoon")] == ["Z-D"]
    assert [z["id"] for z in filter_zones(results, query="z-f")] == ["Z-F"]
    assert filter_zones(results, query="atlantis") == []


def test_sort_by_score_and_name(results):
    desc = [z["score"] for z in filter_zones(results, sort="score_desc")]
    assert desc == sorted(desc, reverse=True)
    asc = [z["score"] for z in filter_zones(results, sort="score_asc")]
    assert asc == sorted(asc)
    names = [z["name"] for z in filter_zones(results, sort="name")]
    assert names == sorted(names, key=str.lower)


def test_filters_combine(results):
    zones = filter_zones(results, category="moderate", query="zone", sort="score_desc")
    assert [z["id"] for z in zones] == ["Z-A", "Z-E", "Z-G"]


def test_unknown_filter_values_are_rejected(results):
    with pytest.raises(ValueError):
        filter_zones(results, category="extreme")
    with pytest.raises(ValueError):
        filter_zones(results, sort="random")


# 10. Selection of individual zones -----------------------------------------
def test_find_zone(results):
    assert find_zone(results, "z-b")["name"] == "Demo Zone B · Harbour Flats"
    assert find_zone(results, "Z-X") is None


# 7. API responses -----------------------------------------------------------
def test_index_page_loads_and_says_simulated(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Simulated data" in response.data and b"Demonstration only" in response.data


def test_api_model(client):
    data = client.get("/api/model").get_json()
    assert data["weights"] == DEFAULT_WEIGHTS
    assert [i["key"] for i in data["indicators"]][0] == "rainfall_intensity"


def test_api_zones_returns_scored_zones(client):
    response = client.get("/api/zones")
    data = response.get_json()
    assert response.status_code == 200 and data["simulated"] is True
    assert data["count"] == data["total"] == 8
    zone_b = next(z for z in data["zones"] if z["id"] == "Z-B")
    assert zone_b["score"] == 78.2 and zone_b["category"] == "High"
    assert zone_b["contributions"]["flood_exposure"] == 26.4


def test_api_zones_filters_and_sorts(client):
    data = client.get("/api/zones?category=low&sort=score_asc").get_json()
    assert [z["id"] for z in data["zones"]] == ["Z-C", "Z-H", "Z-F"]
    assert data["total"] == 8


def test_api_zones_bad_filter_is_400(client):
    response = client.get("/api/zones?category=purple")
    assert response.status_code == 400
    assert "Category must be" in response.get_json()["error"]


def test_api_single_zone_and_404(client):
    assert client.get("/api/zones/Z-C").get_json()["zone"]["category"] == "Low"
    missing = client.get("/api/zones/Z-99")
    assert missing.status_code == 404 and "Z-99" in missing.get_json()["error"]


def test_api_missing_dataset_returns_503_message(client, data_dir):
    (data_dir / "zones.json").unlink()
    for url in ("/api/zones", "/api/summary", "/api/zones/Z-A"):
        response = client.get(url)
        assert response.status_code == 503
        assert response.get_json() == {"error": "The zone dataset file could not be found."}


def test_api_invalid_json_returns_503_message(client, data_dir):
    (data_dir / "zones.json").write_text("{ not json", encoding="utf-8")
    response = client.get("/api/summary")
    assert response.status_code == 503 and "not valid JSON" in response.get_json()["error"]


def test_api_reports_rejected_zones(client, write_zones):
    write_zones({"zones": [make_zone("Z-1", "Fine"), make_zone("Z-2", "Broken", wind_intensity="windy")]})
    data = client.get("/api/zones").get_json()
    assert [z["id"] for z in data["zones"]] == ["Z-1"]
    assert data["problems"][0]["id"] == "Z-2"


def test_api_score_valid_and_invalid(client):
    good = client.post("/api/score", json={"indicators": {"rainfall_intensity": 75, "flood_exposure": 88,
                       "wind_intensity": 60, "temperature_anomaly": 50, "coastal_exposure": 95}})
    assert good.status_code == 200 and good.get_json()["result"]["score"] == 78.2

    bad = client.post("/api/score", json={"indicators": {"rainfall_intensity": 101}})
    assert bad.status_code == 422
    assert set(bad.get_json()["fields"]) == {"rainfall_intensity", "flood_exposure", "wind_intensity",
                                             "temperature_anomaly", "coastal_exposure"}


def test_api_score_needs_json(client):
    assert client.post("/api/score", data="hello").status_code == 400


def test_unknown_api_path_and_method(client):
    assert client.get("/api/nothing").status_code == 404
    assert client.delete("/api/zones").status_code == 405


def test_security_headers_and_data_folder_not_served(client):
    response = client.get("/")
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get("/data/zones.json").status_code == 404
