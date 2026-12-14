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

# Oman's peril values from INFORM Risk 2026 (see data/zones.json).
OMAN = {"coastal_flood": 56, "river_flood": 19, "tropical_cyclone": 38, "earthquake": 1, "tsunami": 90}


# 1. Correct risk score calculation --------------------------------------
def test_score_matches_the_formula_worked_by_hand():
    # 56x0.30 + 19x0.25 + 38x0.20 + 1x0.15 + 90x0.10 = 16.8 + 4.75 + 7.6 + 0.15 + 9 = 38.3
    assert calculate_score(OMAN) == pytest.approx(38.3, abs=0.05)


def test_contributions_are_value_times_weight():
    points = calculate_contributions(OMAN)
    assert points["coastal_flood"] == pytest.approx(16.8)
    assert points["tsunami"] == pytest.approx(9.0)
    assert sum(points.values()) == pytest.approx(38.3)


def test_all_zero_and_all_hundred_give_the_ends_of_the_scale():
    zeros = dict.fromkeys(OMAN, 0)
    hundreds = dict.fromkeys(OMAN, 100)
    assert calculate_score(zeros) == 0
    assert calculate_score(hundreds) == 100


def test_custom_weights_change_the_score():
    flood_only = dict.fromkeys(DEFAULT_WEIGHTS, 0.0)
    flood_only["tsunami"] = 1.0
    assert calculate_score(OMAN, flood_only) == 90


def test_decimal_values_are_accepted():
    values = dict.fromkeys(OMAN, 12.5)
    assert calculate_score(values) == 12.5


# 2. Correct risk category classification --------------------------------
@pytest.mark.parametrize("score, expected", [
    (0, "Low"), (19.9, "Low"), (20, "Moderate"), (34.9, "Moderate"), (35, "High"), (100, "High"),
])
def test_category_boundaries(score, expected):
    assert classify(score) == expected


def test_thresholds_are_configurable():
    strict = {"moderate_from": 20, "high_from": 50}  # different from the defaults (20 and 35)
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
    bad = dict(DEFAULT_WEIGHTS, coastal_flood=0.5)
    with pytest.raises(ModelConfigError, match="add up to 1.0"):
        validate_weights(bad)


def test_missing_or_unknown_weights_are_rejected():
    missing = dict(DEFAULT_WEIGHTS)
    del missing["tropical_cyclone"]
    with pytest.raises(ModelConfigError, match="Missing weight"):
        validate_weights(missing)
    with pytest.raises(ModelConfigError, match="Unknown indicator"):
        validate_weights(dict(DEFAULT_WEIGHTS, humidity=0.0))


def test_negative_weight_is_rejected():
    with pytest.raises(ModelConfigError):
        validate_weights(dict(DEFAULT_WEIGHTS, river_flood=-0.25, coastal_flood=0.8))


# 4. Invalid environmental values -----------------------------------------
@pytest.mark.parametrize("bad_value", [-1, 100.1, 250, "abc", True, float("nan"), float("inf"), [50]])
def test_invalid_values_are_rejected(bad_value):
    with pytest.raises(RiskInputError) as error:
        validate_indicators(dict(OMAN, coastal_flood=bad_value))
    assert "coastal_flood" in error.value.errors


def test_numbers_typed_as_text_are_accepted():
    assert validate_indicators(dict(OMAN, tropical_cyclone="38"))["tropical_cyclone"] == 38.0


def test_every_problem_is_reported_at_once():
    with pytest.raises(RiskInputError) as error:
        validate_indicators(dict(OMAN, river_flood=-5, tropical_cyclone="lots"))
    assert set(error.value.errors) == {"river_flood", "tropical_cyclone"}


# 5. Missing values -------------------------------------------------------
def test_missing_indicator_is_rejected():
    values = dict(OMAN)
    del values["tsunami"]
    with pytest.raises(RiskInputError) as error:
        validate_indicators(values)
    assert error.value.errors == {"tsunami": "Tsunami is missing."}


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_empty_values_count_as_missing(empty):
    with pytest.raises(RiskInputError, match="missing"):
        validate_indicators(dict(OMAN, river_flood=empty))


def test_indicators_must_be_a_dictionary():
    with pytest.raises(RiskInputError):
        validate_indicators([56, 19, 38, 1, 90])


# Explanations -------------------------------------------------------------
def test_explanation_is_built_from_the_numbers():
    result = assess(OMAN, "Oman")
    assert result["explanation"].startswith("Oman has a peril score of 38.3 out of 100, classified as High.")
    assert "Coastal flood contributes the largest share" in result["explanation"]
    assert "(16.8 points, 44%)" in result["explanation"]
    assert "followed by tsunami" in result["explanation"]


def test_explanation_names_a_different_driver_when_the_data_differs():
    shaky = {"coastal_flood": 5, "river_flood": 5, "tropical_cyclone": 0, "earthquake": 90, "tsunami": 10}
    assert "Earthquake contributes the largest share" in assess(shaky, "Shaky")["explanation"]


def test_explanation_for_an_all_zero_zone():
    text = explain("Calm", 0, "Low", dict.fromkeys(OMAN, 0.0))
    assert "All of its perils are at zero" in text


def test_assess_returns_every_part():
    result = assess(OMAN, "Oman", DEFAULT_WEIGHTS, DEFAULT_THRESHOLDS)
    assert set(result) == {"indicators", "contributions", "score", "category", "explanation"}
    assert result["category"] == "High"
