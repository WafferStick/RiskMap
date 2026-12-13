"""Tests for the scoring engine (risk_calculator.py)."""

import math

import pytest

from risk_calculator import (
    DEFAULT_THRESHOLDS,
    DEFAULT_WEIGHTS,
    ModelConfigError,
    RiskInputError,
    assess,
    calculate_contributions,
    calculate_score,
    classify,
    explain,
    validate_indicators,
    validate_thresholds,
    validate_weights,
)

ZONE_B = {"rainfall_intensity": 75, "flood_exposure": 88, "wind_intensity": 60,
          "temperature_anomaly": 50, "coastal_exposure": 95}


# 1. Correct risk score calculation --------------------------------------
def test_score_matches_the_formula_worked_by_hand():
    # 75x0.25 + 88x0.30 + 60x0.15 + 50x0.10 + 95x0.20 = 18.75 + 26.4 + 9 + 5 + 19 = 78.15
    assert calculate_score(ZONE_B) == pytest.approx(78.2, abs=0.05)


def test_contributions_are_value_times_weight():
    points = calculate_contributions(ZONE_B)
    assert points["flood_exposure"] == pytest.approx(26.4)
    assert points["coastal_exposure"] == pytest.approx(19.0)
    assert sum(points.values()) == pytest.approx(78.15)


def test_all_zero_and_all_hundred_give_the_ends_of_the_scale():
    zeros = dict.fromkeys(ZONE_B, 0)
    hundreds = dict.fromkeys(ZONE_B, 100)
    assert calculate_score(zeros) == 0
    assert calculate_score(hundreds) == 100


def test_custom_weights_change_the_score():
    flood_only = dict.fromkeys(DEFAULT_WEIGHTS, 0.0)
    flood_only["flood_exposure"] = 1.0
    assert calculate_score(ZONE_B, flood_only) == 88


def test_decimal_values_are_accepted():
    values = dict.fromkeys(ZONE_B, 12.5)
    assert calculate_score(values) == 12.5


# 2. Correct risk category classification --------------------------------
@pytest.mark.parametrize("score, expected", [
    (0, "Low"), (34.9, "Low"), (35, "Moderate"), (64.9, "Moderate"), (65, "High"), (100, "High"),
])
def test_category_boundaries(score, expected):
    assert classify(score) == expected


def test_thresholds_are_configurable():
    strict = {"moderate_from": 20, "high_from": 50}
    assert classify(30, strict) == "Moderate"
    assert classify(55, strict) == "High"


def test_invalid_thresholds_are_rejected():
    with pytest.raises(ModelConfigError):
        validate_thresholds({"moderate_from": 70, "high_from": 40})
    with pytest.raises(ModelConfigError):
        validate_thresholds({"moderate_from": 35})


def test_classify_rejects_scores_outside_the_scale():
    with pytest.raises(RiskInputError):
        classify(120)


# 3. Weights adding up to 1.0 ---------------------------------------------
def test_default_weights_add_up_to_one():
    assert math.isclose(sum(DEFAULT_WEIGHTS.values()), 1.0)
    assert validate_weights(DEFAULT_WEIGHTS) == DEFAULT_WEIGHTS


def test_weights_that_do_not_add_up_to_one_are_rejected():
    bad = dict(DEFAULT_WEIGHTS, flood_exposure=0.5)
    with pytest.raises(ModelConfigError, match="add up to 1.0"):
        validate_weights(bad)


def test_missing_or_unknown_weights_are_rejected():
    missing = dict(DEFAULT_WEIGHTS)
    del missing["wind_intensity"]
    with pytest.raises(ModelConfigError, match="Missing weight"):
        validate_weights(missing)
    with pytest.raises(ModelConfigError, match="Unknown indicator"):
        validate_weights(dict(DEFAULT_WEIGHTS, humidity=0.0))


def test_negative_weight_is_rejected():
    with pytest.raises(ModelConfigError):
        validate_weights(dict(DEFAULT_WEIGHTS, rainfall_intensity=-0.25, flood_exposure=0.8))


# 4. Invalid environmental values -----------------------------------------
@pytest.mark.parametrize("bad_value", [-1, 100.1, 250, "abc", True, float("nan"), float("inf"), [50]])
def test_invalid_values_are_rejected(bad_value):
    with pytest.raises(RiskInputError) as error:
        validate_indicators(dict(ZONE_B, flood_exposure=bad_value))
    assert "flood_exposure" in error.value.errors


def test_numbers_typed_as_text_are_accepted():
    assert validate_indicators(dict(ZONE_B, wind_intensity="60"))["wind_intensity"] == 60.0


def test_every_problem_is_reported_at_once():
    with pytest.raises(RiskInputError) as error:
        validate_indicators(dict(ZONE_B, rainfall_intensity=-5, wind_intensity="lots"))
    assert set(error.value.errors) == {"rainfall_intensity", "wind_intensity"}


# 5. Missing values -------------------------------------------------------
def test_missing_indicator_is_rejected():
    values = dict(ZONE_B)
    del values["coastal_exposure"]
    with pytest.raises(RiskInputError) as error:
        validate_indicators(values)
    assert error.value.errors == {"coastal_exposure": "Coastal exposure is missing."}


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_empty_values_count_as_missing(empty):
    with pytest.raises(RiskInputError, match="missing"):
        validate_indicators(dict(ZONE_B, rainfall_intensity=empty))


def test_indicators_must_be_a_dictionary():
    with pytest.raises(RiskInputError):
        validate_indicators([75, 88, 60, 50, 95])


# Explanations -------------------------------------------------------------
def test_explanation_is_built_from_the_numbers():
    result = assess(ZONE_B, "Zone B")
    assert result["explanation"].startswith("Zone B has a simulated risk score of 78.2, classified as High.")
    assert "Flood exposure contributes the largest share" in result["explanation"]
    assert "followed by coastal exposure" in result["explanation"]


def test_explanation_names_a_different_driver_when_the_data_differs():
    windy = {"rainfall_intensity": 10, "flood_exposure": 5, "wind_intensity": 90,
             "temperature_anomaly": 20, "coastal_exposure": 10}
    assert "Wind intensity contributes the largest share" in assess(windy, "Windy")["explanation"]


def test_explanation_for_an_all_zero_zone():
    text = explain("Calm", 0, "Low", dict.fromkeys(ZONE_B, 0.0))
    assert "no factor adds to the score" in text


def test_assess_returns_every_part():
    result = assess(ZONE_B, "Zone B", DEFAULT_WEIGHTS, DEFAULT_THRESHOLDS)
    assert set(result) == {"indicators", "contributions", "score", "category", "explanation"}
    assert result["category"] == "High"
