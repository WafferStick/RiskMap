"""
Working with many zones at once: scoring them all, dashboard statistics,
and filtering, searching and sorting.
"""

from geo import earthquakes_near
from inform import check_published_score
from risk_calculator import INDICATOR_KEYS, INDICATOR_LABELS, assess

# How far around each capital to count earthquakes.
EARTHQUAKE_RADIUS_KM = 300

CATEGORIES = ["Low", "Moderate", "High"]
SORT_OPTIONS = {"score_desc", "score_asc", "name"}


def assess_zones(zones, weights, thresholds, earthquakes=None):
    """Run the risk engine on every zone and return one result per zone.

    Each result also carries the zone's context (INFORM figures, hazard
    levels, past alerts), a check of the published INFORM score, and facts
    about nearby earthquakes when a list of earthquakes is given.
    """
    results = []
    for zone in zones:
        result = assess(zone["indicators"], zone["name"], weights, thresholds)
        top_factor = max(result["contributions"], key=result["contributions"].get)
        context = zone.get("context") or {"inform": None, "thinkhazard": [], "events": []}
        results.append({
            "id": zone["id"],
            "name": zone["name"],
            "location": zone["location"],
            "capital": zone.get("capital", ""),
            "description": zone["description"],
            **result,
            "top_factor": top_factor,
            "context": context,
            "inform_check": check_published_score(context["inform"]) if context["inform"] else None,
            "earthquakes": (earthquakes_near(zone["location"], earthquakes, EARTHQUAKE_RADIUS_KM)
                            if earthquakes is not None else None),
        })
    return results


def dashboard_summary(results):
    """Calculate every dashboard figure from the zone results."""
    total = len(results)
    counts = {category: 0 for category in CATEGORIES}
    for zone in results:
        counts[zone["category"]] += 1

    highest = max(results, key=lambda zone: zone["score"]) if results else None
    average = round(sum(zone["score"] for zone in results) / total, 1) if total else None

    indicator_summary = []
    for key in INDICATOR_KEYS:
        values = [zone["indicators"][key] for zone in results]
        peak = max(results, key=lambda zone: zone["indicators"][key]) if results else None
        indicator_summary.append({
            "key": key,
            "label": INDICATOR_LABELS[key],
            "average": round(sum(values) / len(values), 1) if values else None,
            "min": min(values) if values else None,
            "max": max(values) if values else None,
            "highest_zone": {"id": peak["id"], "name": peak["name"]} if peak else None,
        })

    return {
        "total_zones": total,
        "counts": counts,
        "average_score": average,
        "highest_zone": (
            {"id": highest["id"], "name": highest["name"], "score": highest["score"],
             "category": highest["category"]} if highest else None
        ),
        "indicators": indicator_summary,
    }


def filter_zones(results, category=None, query=None, sort=None):
    """Return the zones that match a category and search text, in the chosen order.

    category: "low", "moderate", "high", "all" or None (any letter case)
    query:    text to find in the zone name or identifier
    sort:     "score_desc", "score_asc", "name" or None (keep dataset order)
    Raises ValueError for an unknown category or sort option.
    """
    matches = list(results)

    if category and category.lower() != "all":
        wanted = category.strip().capitalize()
        if wanted not in CATEGORIES:
            raise ValueError("Category must be low, moderate, high or all.")
        matches = [zone for zone in matches if zone["category"] == wanted]

    if query and query.strip():
        text = query.strip().lower()
        matches = [zone for zone in matches if text in zone["name"].lower() or text in zone["id"].lower()]

    if sort:
        if sort not in SORT_OPTIONS:
            raise ValueError("Sort must be score_desc, score_asc or name.")
        if sort == "name":
            matches.sort(key=lambda zone: zone["name"].lower())
        else:
            matches.sort(key=lambda zone: zone["score"], reverse=(sort == "score_desc"))

    return matches


def find_zone(results, zone_id):
    """Return the zone with this identifier, or None."""
    for zone in results:
        if zone["id"].lower() == zone_id.lower():
            return zone
    return None
