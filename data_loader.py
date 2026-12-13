"""
Loading the JSON files safely.

Every problem (a missing file, broken JSON, a zone with a bad value) is turned
into a clear message instead of a crash, so the website can tell people what
went wrong rather than showing wrong numbers.
"""

import json

from risk_calculator import (
    ModelConfigError,
    RiskInputError,
    validate_indicators,
    validate_thresholds,
    validate_weights,
)


class DatasetError(Exception):
    """The data cannot be used at all. The message is safe to show to users."""


def read_json(path, description):
    """Open a JSON file and return its contents as Python lists/dictionaries."""
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        raise DatasetError(f"The {description} file could not be found.") from None
    except json.JSONDecodeError as error:
        raise DatasetError(
            f"The {description} file is not valid JSON (line {error.lineno}, column {error.colno})."
        ) from None
    except (OSError, UnicodeDecodeError):
        raise DatasetError(f"The {description} file could not be read.") from None


def load_model_config(path):
    """Load and check the weights and thresholds."""
    data = read_json(path, "model settings")
    if not isinstance(data, dict):
        raise DatasetError("The model settings file must contain a JSON object.")
    try:
        weights = validate_weights(data.get("weights"))
        thresholds = validate_thresholds(data.get("thresholds"))
    except ModelConfigError as error:
        raise DatasetError(f"The model settings are invalid: {error}") from None
    return {"weights": weights, "thresholds": thresholds}


def load_zones(path):
    """Load the zones and check every one of them.

    Returns (zones, problems, dataset_info):
      zones        - the zones that passed every check
      problems     - one entry per rejected zone, saying why it was rejected
      dataset_info - the "dataset" block (name, notice and so on)

    A bad zone is left out and reported, never shown with wrong numbers.
    If no zone passes, the whole dataset is rejected.
    """
    data = read_json(path, "zone dataset")
    if not isinstance(data, dict) or not isinstance(data.get("zones"), list):
        raise DatasetError('The zone dataset must be a JSON object with a "zones" list.')

    dataset_info = data.get("dataset") if isinstance(data.get("dataset"), dict) else {}
    zones, problems, seen_ids = [], [], set()

    for position, raw in enumerate(data["zones"], start=1):
        errors = []
        if not isinstance(raw, dict):
            problems.append({"id": f"entry {position}", "errors": ["Zone entry must be an object."]})
            continue

        zone_id = raw.get("id")
        if not isinstance(zone_id, str) or not zone_id.strip():
            errors.append("Zone identifier is missing.")
            zone_id = f"entry {position}"
        elif zone_id.strip() in seen_ids:
            errors.append("Zone identifier is used more than once.")

        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append("Zone name is missing.")

        location = raw.get("location")
        if not _valid_location(location):
            errors.append("Location must have a latitude (-90 to 90) and longitude (-180 to 180).")

        try:
            indicators = validate_indicators(raw.get("indicators"))
        except RiskInputError as error:
            errors.extend(error.errors.values())

        if errors:
            problems.append({"id": zone_id, "errors": errors})
            continue

        seen_ids.add(zone_id.strip())
        zones.append({
            "id": zone_id.strip(),
            "name": name.strip(),
            "location": {"lat": float(location["lat"]), "lng": float(location["lng"])},
            "description": raw.get("description", "") if isinstance(raw.get("description"), str) else "",
            "indicators": indicators,
        })

    if not zones:
        raise DatasetError("The zone dataset contains no valid zones.")
    return zones, problems, dataset_info


def _valid_location(location):
    if not isinstance(location, dict):
        return False
    lat, lng = location.get("lat"), location.get("lng")
    numbers = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lng))
    return numbers and -90 <= lat <= 90 and -180 <= lng <= 180
