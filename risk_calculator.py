"""
RiskMap risk calculation engine.

This file contains the maths behind every risk score. It knows nothing about
Flask, web pages or JSON files: it only takes numbers in and gives results
back. Keeping it separate makes it easy to read and easy to test on its own.

IMPORTANT: the weights and thresholds below are for demonstration only. They
are not scientifically validated and must not be used to assess real risk.
"""

import math

# ---------------------------------------------------------------------------
# The five environmental indicators
# ---------------------------------------------------------------------------
# Each indicator has a "key" (the name used in the JSON data) and a "label"
# (the name shown to people). The order here is the order used everywhere.
INDICATORS = [
    {"key": "rainfall_intensity", "label": "Rainfall intensity"},
    {"key": "flood_exposure", "label": "Flood exposure"},
    {"key": "wind_intensity", "label": "Wind intensity"},
    {"key": "temperature_anomaly", "label": "Temperature anomaly"},
    {"key": "coastal_exposure", "label": "Coastal exposure"},
]

INDICATOR_KEYS = [indicator["key"] for indicator in INDICATORS]
INDICATOR_LABELS = {indicator["key"]: indicator["label"] for indicator in INDICATORS}

# Default weights: how much each indicator counts towards the final score.
# They must add up to 1.0 (that is, 100%).
DEFAULT_WEIGHTS = {
    "rainfall_intensity": 0.25,
    "flood_exposure": 0.30,
    "wind_intensity": 0.15,
    "temperature_anomaly": 0.10,
    "coastal_exposure": 0.20,
}

# Default category thresholds: a score below 35 is Low, below 65 is
# Moderate, and 65 or more is High.
DEFAULT_THRESHOLDS = {"moderate_from": 35, "high_from": 65}

MIN_VALUE = 0
MAX_VALUE = 100

# How close to 1.0 the weights must add up. Computers store decimals slightly
# imprecisely (0.1 + 0.2 is 0.30000000000000004), so we allow a tiny gap.
WEIGHT_TOLERANCE = 1e-9


class RiskInputError(ValueError):
    """Raised when indicator values are missing or invalid.

    `errors` is a dictionary of {indicator key: message}, so the website can
    show each message next to the right field.
    """

    def __init__(self, errors):
        self.errors = errors
        super().__init__("; ".join(f"{key}: {message}" for key, message in errors.items()))


class ModelConfigError(ValueError):
    """Raised when the weights or thresholds are not usable."""


# ---------------------------------------------------------------------------
# Checking the model settings
# ---------------------------------------------------------------------------
def validate_weights(weights):
    """Check the weights and return them as a clean dictionary of floats.

    Rules: one weight for every indicator, no unknown indicators, each weight
    a number from 0 to 1, and all weights adding up to 1.0.
    """
    if not isinstance(weights, dict):
        raise ModelConfigError("Weights must be a dictionary of indicator: weight.")

    missing = [key for key in INDICATOR_KEYS if key not in weights]
    unknown = [key for key in weights if key not in INDICATOR_KEYS]
    if missing:
        raise ModelConfigError(f"Missing weight for: {', '.join(missing)}.")
    if unknown:
        raise ModelConfigError(f"Unknown indicator in weights: {', '.join(unknown)}.")

    clean = {}
    for key in INDICATOR_KEYS:
        value = weights[key]
        if not _is_real_number(value) or not 0 <= value <= 1:
            raise ModelConfigError(f"Weight for {key} must be a number from 0 to 1.")
        clean[key] = float(value)

    total = sum(clean.values())
    if not math.isclose(total, 1.0, abs_tol=WEIGHT_TOLERANCE):
        raise ModelConfigError(f"Weights must add up to 1.0, but they add up to {total:.4f}.")
    return clean


def validate_thresholds(thresholds):
    """Check the category thresholds and return them as a clean dictionary.

    Rules: 0 < moderate_from < high_from <= 100.
    """
    if not isinstance(thresholds, dict):
        raise ModelConfigError("Thresholds must be a dictionary.")
    try:
        moderate_from = thresholds["moderate_from"]
        high_from = thresholds["high_from"]
    except KeyError as missing:
        raise ModelConfigError(f"Missing threshold: {missing.args[0]}.") from None

    for name, value in (("moderate_from", moderate_from), ("high_from", high_from)):
        if not _is_real_number(value):
            raise ModelConfigError(f"Threshold {name} must be a number.")
    if not MIN_VALUE < moderate_from < high_from <= MAX_VALUE:
        raise ModelConfigError("Thresholds must satisfy 0 < moderate_from < high_from <= 100.")
    return {"moderate_from": float(moderate_from), "high_from": float(high_from)}


# ---------------------------------------------------------------------------
# Checking indicator values
# ---------------------------------------------------------------------------
def validate_indicators(values):
    """Check the five indicator values and return them as floats.

    Every indicator must be present and be a number from 0 to 100.
    If anything is wrong, RiskInputError lists every problem at once.
    """
    if not isinstance(values, dict):
        raise RiskInputError({"indicators": "Indicator values must be provided as a set of named values."})

    errors = {}
    clean = {}
    for key in INDICATOR_KEYS:
        label = INDICATOR_LABELS[key]
        value = values.get(key)

        if value is None or (isinstance(value, str) and value.strip() == ""):
            errors[key] = f"{label} is missing."
            continue

        # Text such as "72" from a web form is converted to a number.
        if isinstance(value, str):
            try:
                value = float(value)
            except ValueError:
                errors[key] = f"{label} must be a number."
                continue

        if not _is_real_number(value):
            errors[key] = f"{label} must be a number."
        elif not MIN_VALUE <= value <= MAX_VALUE:
            errors[key] = f"{label} must be between {MIN_VALUE} and {MAX_VALUE} (got {value:g})."
        else:
            clean[key] = float(value)

    if errors:
        raise RiskInputError(errors)
    return clean


def _is_real_number(value):
    """True for ordinary numbers. False for True/False, text, NaN and infinity."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value)


# ---------------------------------------------------------------------------
# The calculation
# ---------------------------------------------------------------------------
def calculate_contributions(values, weights=None):
    """Return how many points each indicator adds to the score.

    contribution = indicator value x indicator weight
    Example: flood exposure 80 x weight 0.30 = 24 points.
    """
    weights = validate_weights(weights if weights is not None else DEFAULT_WEIGHTS)
    clean = validate_indicators(values)
    return {key: clean[key] * weights[key] for key in INDICATOR_KEYS}


def calculate_score(values, weights=None):
    """Return the weighted risk score from 0 to 100, rounded to 1 decimal place.

    Risk score = rainfall x 0.25 + flood x 0.30 + wind x 0.15
                 + temperature x 0.10 + coastal x 0.20
    """
    contributions = calculate_contributions(values, weights)
    return round(sum(contributions.values()), 1)


def classify(score, thresholds=None):
    """Return "Low", "Moderate" or "High" for a score."""
    thresholds = validate_thresholds(thresholds if thresholds is not None else DEFAULT_THRESHOLDS)
    if not _is_real_number(score) or not MIN_VALUE <= score <= MAX_VALUE:
        raise RiskInputError({"score": "Score must be a number from 0 to 100."})
    if score >= thresholds["high_from"]:
        return "High"
    if score >= thresholds["moderate_from"]:
        return "Moderate"
    return "Low"


def explain(name, score, category, contributions):
    """Write a plain-English explanation from the calculated numbers.

    Nothing here is written for a particular zone: the sentence is built
    from whichever indicator contributes the most points.
    """
    ranked = sorted(contributions.items(), key=lambda item: item[1], reverse=True)
    top_key, top_points = ranked[0]
    second_key, _ = ranked[1]

    if score > 0:
        share = round(100 * top_points / sum(contributions.values()))
        driver = (
            f"{INDICATOR_LABELS[top_key]} contributes the largest share of its calculated score "
            f"({top_points:.1f} points, {share}%), followed by {INDICATOR_LABELS[second_key].lower()}."
        )
    else:
        driver = "All of its indicators are at zero, so no factor adds to the score."

    return f"{name} has a simulated risk score of {score:g}, classified as {category}. {driver}"


def assess(values, name="This zone", weights=None, thresholds=None):
    """Run the whole engine for one set of values and return every result.

    This is the function the rest of the app uses.
    """
    weights = validate_weights(weights if weights is not None else DEFAULT_WEIGHTS)
    thresholds = validate_thresholds(thresholds if thresholds is not None else DEFAULT_THRESHOLDS)
    clean = validate_indicators(values)

    contributions = {key: clean[key] * weights[key] for key in INDICATOR_KEYS}
    score = round(sum(contributions.values()), 1)
    category = classify(score, thresholds)

    return {
        "indicators": clean,
        "contributions": {key: round(points, 2) for key, points in contributions.items()},
        "score": score,
        "category": category,
        "explanation": explain(name, score, category, contributions),
    }
