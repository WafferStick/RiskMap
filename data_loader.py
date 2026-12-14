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


THINKHAZARD_LEVELS = ("Very low", "Low", "Medium", "High", "No Data")
INFORM_FIELDS = ("risk", "hazard", "vulnerability", "coping")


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
    data = read_json(path, "country dataset")
    if not isinstance(data, dict) or not isinstance(data.get("zones"), list):
        raise DatasetError('The country dataset must be a JSON object with a "zones" list.')

    dataset_info = data.get("dataset") if isinstance(data.get("dataset"), dict) else {}
    zones, problems, seen_ids = [], [], set()

    for position, raw in enumerate(data["zones"], start=1):
        errors = []
        if not isinstance(raw, dict):
            problems.append({"id": f"entry {position}", "errors": ["Entry must be an object."]})
            continue

        zone_id = raw.get("id")
        if not isinstance(zone_id, str) or not zone_id.strip():
            errors.append("Identifier is missing.")
            zone_id = f"entry {position}"
        elif zone_id.strip() in seen_ids:
            errors.append("Identifier is used more than once.")

        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append("Name is missing.")

        location = raw.get("location")
        if not _valid_location(location):
            errors.append("Location must have a latitude (-90 to 90) and longitude (-180 to 180).")

        try:
            indicators = validate_indicators(raw.get("indicators"))
        except RiskInputError as error:
            errors.extend(error.errors.values())

        context, context_errors = _check_context(raw.get("context"))
        errors.extend(context_errors)

        if errors:
            problems.append({"id": zone_id, "errors": errors})
            continue

        seen_ids.add(zone_id.strip())
        zones.append({
            "id": zone_id.strip(),
            "name": name.strip(),
            "location": {"lat": float(location["lat"]), "lng": float(location["lng"])},
            "description": raw.get("description", "") if isinstance(raw.get("description"), str) else "",
            "capital": raw.get("capital", "") if isinstance(raw.get("capital"), str) else "",
            "indicators": indicators,
            "context": context,
        })

    if not zones:
        raise DatasetError("The country dataset contains no valid entries.")
    return zones, problems, dataset_info


def _valid_location(location):
    if not isinstance(location, dict):
        return False
    lat, lng = location.get("lat"), location.get("lng")
    numbers = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lng))
    return numbers and -90 <= lat <= 90 and -180 <= lng <= 180


def _number_between(value, low, high):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high


def _check_context(context):
    """Check the optional "context" block (INFORM figures, hazard levels, events).

    Returns (clean_context, errors). A zone without a context block is fine;
    a context block with wrong values is an error, like a wrong score value.
    """
    if context is None:
        return {"inform": None, "thinkhazard": [], "events": []}, []
    if not isinstance(context, dict):
        return None, ["Context must be an object."]

    errors = []
    inform = context.get("inform")
    if inform is not None:
        if not isinstance(inform, dict) or not all(_number_between(inform.get(f), 0, 10) for f in INFORM_FIELDS):
            errors.append("INFORM figures (risk, hazard, vulnerability, coping) must be numbers from 0 to 10.")

    levels = context.get("thinkhazard", [])
    if not isinstance(levels, list) or not all(
            isinstance(item, dict) and isinstance(item.get("hazard"), str) and item.get("level") in THINKHAZARD_LEVELS
            for item in levels):
        errors.append(f"Hazard levels must each have a hazard name and one of: {', '.join(THINKHAZARD_LEVELS)}.")

    events = context.get("events", [])
    if not isinstance(events, list) or not all(
            isinstance(e, dict) and isinstance(e.get("name"), str) and isinstance(e.get("from"), str) for e in events):
        errors.append("Each event needs a name and a start date.")

    if errors:
        return None, errors
    clean_events = [{
        "type": e.get("type") if isinstance(e.get("type"), str) else "",
        "alert": e.get("alert") if isinstance(e.get("alert"), str) else "",
        "name": e["name"],
        "from": e["from"],
        "to": e.get("to") if isinstance(e.get("to"), str) else e["from"],
        # Only web links are kept, so a data file can never add a "javascript:" link.
        "url": e.get("url") if isinstance(e.get("url"), str) and e["url"].startswith("https://") else None,
    } for e in events]
    return {"inform": inform, "thinkhazard": levels, "events": clean_events}, []


def load_earthquakes(path):
    """Load the earthquake list. Bad entries are skipped and counted.

    Returns (earthquakes, info) where info has the source, query and how many
    entries were skipped.
    """
    data = read_json(path, "earthquake")
    if not isinstance(data, dict) or not isinstance(data.get("earthquakes"), list):
        raise DatasetError('The earthquake file must be a JSON object with an "earthquakes" list.')

    quakes, skipped = [], 0
    for raw in data["earthquakes"]:
        if (isinstance(raw, dict) and _number_between(raw.get("magnitude"), 0, 10)
                and _valid_location(raw) and isinstance(raw.get("time"), str)):
            quakes.append({
                "id": str(raw.get("id", "")),
                "magnitude": float(raw["magnitude"]),
                "place": raw.get("place") if isinstance(raw.get("place"), str) else "",
                "time": raw["time"],
                "lat": float(raw["lat"]),
                "lng": float(raw["lng"]),
                "depth_km": raw.get("depth_km") if _number_between(raw.get("depth_km"), -10, 1000) else None,
                "url": raw.get("url") if isinstance(raw.get("url"), str) and raw["url"].startswith("https://") else None,
            })
        else:
            skipped += 1
    info = {"retrieved": data.get("retrieved"), "query": data.get("query", {}), "skipped": skipped}
    return quakes, info
